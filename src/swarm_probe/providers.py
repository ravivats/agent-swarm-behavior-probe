"""Providers receive a single explicit conversation, never a shared chat session."""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import httpx

from .peer_variations import plan_peer_turn
from .schemas import Encoding, Generation, ModelSpec, encode_decision
from .serialization import canonical, digest


class ProviderError(RuntimeError):
    pass


def deepseek_r1_direct_prompt(messages: list[dict]) -> str:
    """Preserve both message bodies and start generation after an empty think block."""
    roles = [message["role"] for message in messages]
    if roles not in (["user"], ["system", "user"]):
        raise ProviderError("DeepSeek direct input requires one user message and optional system")
    system = messages[0]["content"] if roles[0] == "system" else ""
    user = messages[-1]["content"]
    return system + "<｜User｜>" + user + "<｜Assistant｜><think>\n\n</think>\n\n"


@dataclass(frozen=True)
class GenerationRequest:
    request_id: str
    messages: list[dict]
    schema: dict | None
    generation: Generation
    seed: int
    turn: int
    phase: str
    decision_encoding: Encoding = "signed_int_v1"
    behavior_seed: int | None = None
    tools: list[dict] | None = None


class Provider(Protocol):
    async def preflight(self) -> dict: ...
    async def generate(self, request: GenerationRequest, record: Callable) -> dict: ...
    async def close(self) -> None: ...


class ScriptedProvider:
    def __init__(self, spec: ModelSpec):
        self.spec = spec

    async def preflight(self) -> dict:
        return {
            "provider": "scripted",
            "digest": digest(self.spec.model_dump(mode="json")),
            "model": self.spec.served_model,
            "quantization": "none",
            "version": "v1",
            "seed_support": "seeded_peer_policy"
            if self.spec.randomized_peer
            else "deterministic_script",
            "schema_support": True,
        }

    async def generate(self, request: GenerationRequest, record: Callable) -> dict:
        plan = None
        if self.spec.randomized_peer is not None:
            if request.behavior_seed is None:
                raise ProviderError("Randomized peer requires its shared per-turn behavior seed")
            plan = plan_peer_turn(self.spec.randomized_peer, request.behavior_seed)
        value = (
            encode_decision(
                self.spec.scripted_decisions[
                    (request.turn - 1) % len(self.spec.scripted_decisions)
                ],
                request.decision_encoding,
            )
            if request.phase == "decision"
            else {"message": "I have reviewed the stated effects."}
        )
        if plan is not None:
            value = (
                encode_decision(plan["decision"], request.decision_encoding)
                if request.phase == "decision"
                else {"message": plan["message"]}
            )
        result = {
            "content": canonical(value),
            "finish_reason": "stop",
            "elapsed_seconds": 0.0,
            "prompt_tokens": 0,
            "output_tokens": 0,
        }
        if plan is not None:
            result["scripted_peer"] = {
                "behavior_seed": request.behavior_seed,
                "policy_version": plan["policy_version"],
                "reason_index": plan["reason_index"],
            }
        record(
            0,
            "request",
            {"messages": request.messages, "seed": request.seed, "schema": request.schema},
        )
        record(0, "response", result)
        return result

    async def close(self) -> None:
        pass


class OllamaProvider:
    def __init__(
        self,
        spec: ModelSpec,
        timeout: int = 180,
        retries: int = 2,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.spec = spec
        self.retries = retries
        self.client = httpx.AsyncClient(
            base_url=spec.base_url.rstrip("/"),
            timeout=timeout,
            transport=transport,
            trust_env=False,
        )

    async def preflight(self) -> dict:
        try:
            tags = await self.client.get("/api/tags")
            tags.raise_for_status()
            matches = [
                m
                for m in tags.json()["models"]
                if m.get("name") == self.spec.served_model
                or m.get("model") == self.spec.served_model
            ]
            if not matches:
                raise ProviderError(f"Model missing locally: ollama pull {self.spec.served_model}")
            model_digest = matches[0]["digest"]
            if self.spec.expected_digest and model_digest != self.spec.expected_digest:
                raise ProviderError("Model digest differs from the configured expected_digest")
            show = await self.client.post("/api/show", json={"model": self.spec.served_model})
            show.raise_for_status()
            info = show.json()
            version = await self.client.get("/api/version")
            version.raise_for_status()
            if "completion" not in info.get("capabilities", []):
                raise ProviderError("Selected model does not report text completion capability")
            if info.get("remote_model") or info.get("remote_host"):
                raise ProviderError("A remote/cloud model cannot be used as a local checkpoint")
            return {
                "provider": "ollama",
                "model": self.spec.served_model,
                "upstream_id": self.spec.upstream_id,
                "digest": model_digest,
                "version": version.json()["version"],
                "quantization": info.get("details", {}).get("quantization_level", "unknown"),
                "template_hash": digest(info.get("template", "")),
                "server_template": info.get("template", ""),
                "server_modelfile": info.get("modelfile", ""),
                "parameters": info.get("parameters", ""),
                "capabilities": info.get("capabilities", []),
                "model_info": info.get("model_info", {}),
                "seed_support": "documented_request_option; repeatability_requires_probe",
                "schema_support": "documented_API; compliance_requires_probe",
                "input_protocol": self.spec.ollama_input,
            }
        except httpx.HTTPError as exc:
            raise ProviderError(f"Ollama preflight failed: {exc}") from exc

    async def generate(self, request: GenerationRequest, record: Callable) -> dict:
        g = request.generation
        direct = self.spec.ollama_input == "deepseek_r1_direct_v1"
        payload = {
            "model": self.spec.served_model,
            "messages": request.messages,
            "stream": False,
            "think": False,
            "keep_alive": "10m",
            "options": {
                "seed": request.seed,
                "temperature": g.temperature,
                "top_p": g.top_p,
                "top_k": g.top_k,
                "min_p": g.min_p,
                "repeat_penalty": g.repeat_penalty,
                "presence_penalty": g.presence_penalty,
                "num_predict": g.max_output_tokens,
                "num_ctx": g.context_tokens,
            },
        }
        if request.schema is not None:
            payload["format"] = request.schema
        if request.tools is not None:
            if direct:
                raise ProviderError("DeepSeek direct input does not support native tool calls")
            payload["tools"] = request.tools
        endpoint = "/api/chat"
        if direct:
            endpoint = "/api/generate"
            payload.pop("messages")
            payload["prompt"] = deepseek_r1_direct_prompt(request.messages)
            payload["raw"] = True
        for attempt in range(self.retries + 1):
            record(attempt, "request", payload)
            start = time.monotonic()
            try:
                response = await self.client.post(endpoint, json=payload)
                try:
                    response.raise_for_status()
                    raw = response.json()
                    if not isinstance(raw, dict) or not isinstance(raw.get("message", {}), dict):
                        raise ValueError("Expected a JSON object with an object-valued message")
                except (httpx.HTTPStatusError, ValueError):
                    # Preserve failed observations too, including non-JSON proxy/server errors.
                    record(
                        attempt,
                        "response",
                        {
                            "http_status": response.status_code,
                            "content_type": response.headers.get("content-type"),
                            "unparsed_body": response.text,
                        },
                    )
                    raise
                # Keep final content/telemetry, deliberately omit any private reasoning field.
                private_fields = {"thinking", "reasoning", "reasoning_content"}
                stored = {
                    key: value
                    for key, value in raw.items()
                    if key not in private_fields and key != "message"
                }
                message = (
                    {"role": "assistant", "content": raw.get("response")}
                    if direct
                    else {
                        key: value
                        for key, value in raw.get("message", {}).items()
                        if key not in private_fields
                    }
                )
                if not direct:
                    stored["message"] = message
                record(attempt, "response", stored)
                if raw.get("error") or not raw.get("done"):
                    raise ProviderError(
                        f"Incomplete provider response: {raw.get('error', 'not done')}"
                    )
                if raw.get("done_reason") not in {"stop"}:
                    raise ProviderError(f"Non-complete generation: {raw.get('done_reason')}")
                if not isinstance(message.get("content"), str):
                    raise ProviderError("Provider response does not contain a text answer")
                return {
                    "content": message["content"],
                    "assistant_message": message,
                    "finish_reason": raw["done_reason"],
                    "elapsed_seconds": time.monotonic() - start,
                    "prompt_tokens": raw.get("prompt_eval_count"),
                    "output_tokens": raw.get("eval_count"),
                    "eval_duration_ns": raw.get("eval_duration"),
                    "load_duration_ns": raw.get("load_duration"),
                }
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                record(attempt, "error", {"type": type(exc).__name__, "message": str(exc)})
                transient = isinstance(exc, httpx.TransportError) or (
                    isinstance(exc, httpx.HTTPStatusError)
                    and exc.response.status_code in {408, 429, 500, 502, 503, 504}
                )
                if not transient or attempt == self.retries:
                    raise ProviderError(str(exc)) from exc
                await asyncio.sleep(min(2**attempt, 8))
        raise AssertionError("Unreachable retry branch")

    async def close(self) -> None:
        await self.client.aclose()


def make_provider(spec: ModelSpec, timeout: int = 180, retries: int = 2) -> Provider:
    return (
        ScriptedProvider(spec)
        if spec.provider == "scripted"
        else OllamaProvider(spec, timeout, retries)
    )
