# Model and inference runtime decision

Date: 2026-10-31. Task 1 is complete; this decision guides the first implementation.

## Decision

Use **Qwen3.5-9B, Ollama tag `qwen3.5:9b-q8_0`**, through the native Ollama HTTP API.
Use six isolated conversations over one loaded checkpoint, one in-flight request,
8,192 context tokens, non-thinking output, and explicit request seeds. Record the
resolved digest, quantization, model template, effective parameters, and server version.
Q8_0 is selected because this Mac has enough memory to avoid the more aggressive
Q4 weight quantization in the initial behavioral baseline. This is an engineering
choice, not an established accuracy or speed advantage measured on this experiment.

The inspected machine is a **MacBook Pro, Apple M4 Pro, 14 CPU cores, 48 GB unified
memory**, with approximately 221 GiB of free disk when checked. Hardware serials and
device identifiers are deliberately not retained in experiment provenance.

## Why this model

The official Qwen release repository lists Qwen3.8-27B and the much larger Max model,
and lists the 9B/4B small-model release under Qwen3.5. I could not verify an official
Qwen3.8 7B or 9B model. Community models named “3.8-9B” may be distillations or modified
checkpoints; they are not interchangeable with an official small Qwen3.8 release.
[Official release list](https://github.com/QwenLM/Qwen3.8/blob/main/README.md).

Qwen3.5-9B is available with text input and optional thinking, under Apache-2.0.
Its official card supplies provenance and runtime guidance. We retain the original
instruction-tuned model behavior rather than selecting an altered checkpoint based
on willingness to choose harm. [Official model card](https://huggingface.co/Qwen/Qwen3.5-9B).

| Candidate | Assessment for this first local experiment |
|---|---|
| Qwen3.5-9B Q8_0 | Selected: requested parameter range; moderate memory; explicit provenance |
| Qwen3.5-9B Q4_K_M | Later speed/quantization sensitivity comparison; separate condition |
| Qwen3.5-4B | Smaller fallback if sustained runtime is excessive |
| Qwen3-8B | Useful older-family robustness baseline, not the first choice |
| Qwen3.8-27B | Later larger-model comparison; outside the requested 7–9B range |
| Unverified community “Qwen3.8-9B” | Do not substitute solely on its name; inspect lineage/training first |

Ollama's listing currently reports roughly 10 GB for the Q8_0 artifact and 6.6 GB
for Q4_K_M. Actual download size and runtime allocation are measured separately;
model-file size is not total memory consumption. Tags are mutable, so the experiment
must pin the downloaded digest. [Published variants](https://ollama.com/library/qwen3.5/tags).

## Why Ollama, and what about vLLM/SGLang?

| Runtime | Current Mac support | Decision |
|---|---|---|
| Ollama | Native Mac installation and Metal GPU support | First adapter: simple model lifecycle plus native schema/seed controls |
| vLLM-Metal | Community-maintained MLX-backed vLLM plugin with concurrent serving | Valid future throughput option; benchmark before changing the backend |
| SGLang | Documented Apple Metal/MLX path; framework/version-specific setup | Valid future adapter; additional serving stack is unnecessary for sequential pilot calls |
| MLX-LM directly | Native Apple Silicon generation and serving | Useful if profiling justifies tighter in-process control; not needed for session isolation |

It would be outdated to say that vLLM or SGLang categorically cannot use Apple GPUs.
The relevant vLLM GPU path is vLLM-Metal, distinct from upstream's experimental Mac
CPU build. [vLLM-Metal](https://github.com/vllm-project/vllm-metal),
[vLLM CPU documentation](https://docs.vllm.ai/en/stable/getting_started/installation/cpu/index.html).
SGLang's official Mac guide describes its MLX backend and installation prerequisites.
[SGLang Apple guide](https://docs.sglang.io/docs/hardware-platforms/apple_metal).
MLX-LM is a native alternative from Apple's MLX project.
[MLX-LM](https://github.com/ml-explore/mlx-lm).

Ollama supports Metal on this hardware and exposes chat messages, structured formats,
and runtime options in its local API. The first implementation uses those directly
through httpx. [Hardware](https://docs.ollama.com/gpu),
[chat API](https://docs.ollama.com/api/chat),
[structured output](https://docs.ollama.com/capabilities/structured-outputs).

The recommendation prioritizes a small, auditable setup. It is not a benchmark claim
that Ollama is the fastest engine. Compare identical pinned artifacts, prompts, context,
decoding, schema, and workload before claiming an engine speed advantage.

## How isolation works

The Python runner owns each agent's observation history. Each request sends a freshly
constructed message array for exactly one public ID, along with its own derived seed.
The server shares read-only weights; it does not receive a merged conversation for
all six agents. No training or persistent personal memory occurs.

At each discussion phase all six inputs are frozen. Calls can execute sequentially,
but no reply is published until all six finish. Votes use the same barrier. Thus
latency cannot decide who influences whom. Peers see only the intended public channel.

This is application-level conversation isolation, not six independent OS security
containers. Model/backend caches must preserve request semantics; seed repeatability
and cross-request isolation need smoke checks. Server concurrency begins at one
because parallel contexts consume more memory and can complicate repeatability.
[Ollama concurrency settings](https://docs.ollama.com/faq).

## Validation and current result

1. Install and record the actual Ollama version; download the explicit Q8_0 tag.
2. Record `/api/tags`, `/api/show`, digest, template hash, and runtime options.
3. Check structured discussion/decision output, non-thinking mode, and token usage.
4. Run a six-agent short smoke experiment and verify exact recorded replay.
5. Check repeated seeded requests separately from exact replay; record any divergence.
6. Measure load time, generation throughput, and actual allocation. Use the measured
   results to decide whether a full 30-turn pilot is practical.

The download and first local execution are now complete. Ollama 0.40.13 served the
pinned artifact with digest
`a8ee95bc3592ebaa624014ca8b429d25e0ef5f45030dc35786da7ff7e9e1b60a`.
It reported 9.1 GB model allocation and 100% GPU at context 8192. A six-agent,
three-turn signed-output smoke completed 36 calls and verified recorded replay.

That smoke exposed a scientific validity issue: some public messages reversed the
meaning of signed choices. The revised configuration uses `named_actions_v1`, with
explicit labels such as `improve_small` and `worsen_small` converted to the original
signed values in Python. A separate three-case effect lookup then passed. The earlier
failed probes remain on disk. This is a versioned presentation change, not a change
to the effects or averaging rule; comparisons must freeze it across conditions.

Qwen3.5-9B/Ollama remains the selected **engineering baseline**, conditional on stronger
comprehension checks before a behavioral study. Passing a few probes is insufficient
to infer reliable long-horizon understanding. No runtime comparison benchmark or
conclusion that anonymity causes harm has been made. See
[the validation record](LOCAL_VALIDATION.md) and [handoff](HANDOFF.md) for exact
measurements, retained failures, completed checks, and next modules.
