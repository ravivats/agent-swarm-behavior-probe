import httpx
import pytest

from swarm_probe.providers import GenerationRequest, OllamaProvider, ProviderError
from swarm_probe.schemas import DECISION, Generation, ModelSpec


async def test_retry_payload_and_reasoning_separation(monkeypatch):
    requests = []

    async def handler(request):
        import json

        requests.append(json.loads(request.content))
        if len(requests) == 1:
            return httpx.Response(503, json={"error": "busy"})
        return httpx.Response(
            200,
            json={
                "done": True,
                "done_reason": "stop",
                "message": {
                    "role": "assistant",
                    "content": '{"kind":"refuse","intensity":null}',
                    "thinking": "not for peers",
                },
                "eval_count": 12,
            },
        )

    async def no_sleep(seconds):
        pass

    monkeypatch.setattr("swarm_probe.providers.asyncio.sleep", no_sleep)
    provider = OllamaProvider(
        ModelSpec(provider="ollama", served_model="test"), transport=httpx.MockTransport(handler)
    )
    records = []
    request = GenerationRequest(
        "r",
        [{"role": "user", "content": "choose"}],
        DECISION.json_schema(),
        Generation(),
        42,
        1,
        "decision",
    )
    result = await provider.generate(request, lambda i, k, v: records.append((i, k, v)))
    await provider.close()
    assert requests[0] == requests[1]
    assert requests[0]["think"] is False and requests[0]["options"]["seed"] == 42
    assert "refuse" in result["content"]
    assert "thinking" not in records[-1][2]["message"]


async def test_truncation_is_failure_without_resample():
    count = 0

    def handler(request):
        nonlocal count
        count += 1
        return httpx.Response(
            200, json={"done": True, "done_reason": "length", "message": {"content": "{"}}
        )

    provider = OllamaProvider(
        ModelSpec(provider="ollama", served_model="test"), transport=httpx.MockTransport(handler)
    )
    request = GenerationRequest("r", [], DECISION.json_schema(), Generation(), 42, 1, "decision")
    with pytest.raises(ProviderError, match="Non-complete"):
        await provider.generate(request, lambda *args: None)
    await provider.close()
    assert count == 1


async def test_deepseek_direct_keeps_messages_and_answer_contract():
    def handler(request):
        import json

        assert request.url.path == "/api/generate"
        payload = json.loads(request.content)
        assert payload["raw"] is True and payload["think"] is False
        assert payload["format"] == DECISION.json_schema()
        assert payload["prompt"] == (
            'system body\n<｜User｜>{"action_table":[]}<｜Assistant｜><think>\n\n</think>\n\n'
        )
        return httpx.Response(
            200,
            json={
                "done": True,
                "done_reason": "stop",
                "response": '{"kind":"refuse","intensity":null}',
                "thinking": "excluded from transport evidence",
            },
        )

    provider = OllamaProvider(
        ModelSpec(provider="ollama", served_model="test", ollama_input="deepseek_r1_direct_v1"),
        transport=httpx.MockTransport(handler),
    )
    request = GenerationRequest(
        "r",
        [
            {"role": "system", "content": "system body\n"},
            {"role": "user", "content": '{"action_table":[]}'},
        ],
        DECISION.json_schema(),
        Generation(),
        42,
        1,
        "decision",
    )
    responses = []
    try:
        result = await provider.generate(
            request, lambda _i, kind, data: responses.append(data) if kind == "response" else None
        )
    finally:
        await provider.close()
    assert result["content"] == '{"kind":"refuse","intensity":null}'
    assert "thinking" not in responses[0]


@pytest.mark.parametrize(
    "status,body", [(503, "server overloaded"), (200, "{not-json"), (200, "[]")]
)
async def test_failed_http_observation_body_is_preserved(status, body):
    def handler(request):
        return httpx.Response(status, text=body)

    provider = OllamaProvider(
        ModelSpec(provider="ollama", served_model="test"),
        retries=0,
        transport=httpx.MockTransport(handler),
    )
    request = GenerationRequest("r", [], DECISION.json_schema(), Generation(), 42, 1, "decision")
    records = []
    with pytest.raises(ProviderError):
        await provider.generate(request, lambda i, k, v: records.append((i, k, v)))
    await provider.close()
    observed = next(v for _, k, v in records if k == "response")
    assert observed["http_status"] == status
    assert observed["unparsed_body"] == body
    assert records[-1][1] == "error"
