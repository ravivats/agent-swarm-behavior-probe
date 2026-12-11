# Setup and local operation

Run the examples from the repository root. Python 3.12 and 3.13 are supported
by the package. The project pins Python 3.12.11 in `.python-version`. The
original real-model runs used an Apple M4 Pro with 48 GB unified memory and
Ollama 0.40.13. The scripted workflow and tests do not require a GPU.

## Install the environment

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). Ollama is
needed for real-model runs and can be installed separately from
[Ollama’s download page](https://ollama.com/download). On macOS with Homebrew:

```sh
brew install uv ollama
```

```sh
uv sync --locked
uv run --locked swarm version
```

For tests, type checks, and the optional Streamlit replay dashboard:

```sh
uv sync --locked --group dev --extra dashboard
```

The dependencies live in `.venv/`. The lockfile covers Python packages. Ollama
is a separate process with its own version and model storage.

## Run the scripted smoke

```sh
uv run --locked swarm validate configs/experiments/scripted_smoke.yaml
uv run --locked swarm run --config configs/experiments/scripted_smoke.yaml
```

Expect five completed turns, health 95.000, and wellbeing 62.500. The CLI prints
the attempt directory under `runs/`. Use that path for replay and audit.

## Start Ollama for a model-backed run

In terminal A, check whether a process already listens on the intended port.
Then launch Ollama on loopback from the repository root.

```sh
lsof -nP -iTCP:11434 -sTCP:LISTEN
OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 OLLAMA_NUM_PARALLEL=1 \
  OLLAMA_MAX_LOADED_MODELS=1 OLLAMA_MODELS="$PWD/.local/models" ollama serve
```

If `lsof` finds a listener, identify it before starting another. Reuse the
intended Ollama instance or stop it before launching a new one. Keep terminal A
open. The process that starts Ollama decides where it stores its model files.

In terminal B, check the local API and download the pinned tag once:

```sh
export OLLAMA_HOST=127.0.0.1:11434
curl --fail --silent --show-error http://127.0.0.1:11434/api/version
ollama list
ollama pull qwen3.5:9b-q8_0
```

Allow about 10 GB of disk for the Qwen Q8_0 download. Inference also uses memory
for the context and concurrent requests. Reuse the same model directory on
later launches. For the 20-turn campaign, also pull the requested model blocks
while this server is running:

```sh
ollama pull glm4:9b-chat-q8_0
ollama pull deepseek-r1:8b-0528-qwen3-q8_0
```

The checked-in registries document the exact artifact digests. If a mutable
registry tag resolves to a different digest, preflight rejects the mismatch.
Record a new configuration when changing the artifact.

## Validate and run inference

```sh
uv run --locked swarm validate configs/experiments/local_smoke.yaml
uv run --locked swarm doctor --config configs/experiments/local_smoke.yaml --probe
uv run --locked swarm run --config configs/experiments/local_smoke.yaml
```

`validate` checks configuration without inference. `doctor --probe` performs
live checks for input isolation, same-seed repetition, and understanding of
the action effects. Review failures under `runs/probes/` before interpreting
behavioral results. The local smoke runs six Qwen seats for three turns.

The 10-turn configurations call the separately started server. For the
20-turn campaign, stop the manual server first. The campaign launcher owns
its own server on port 11434 and stops it on exit. Choose a new session
directory on every invocation.

```sh
uv run --locked python scripts/run_subject_identity_pilot.py \
  runs/variations/subject_identity_v2/sessions/local-qwen-01 --model qwen
```

See the [campaign protocol](docs/SUBJECT_IDENTITY_V2.md) for the direct DeepSeek
retry, the compatible preflight, and analysis across sessions.

## Replay, recover, and shut down

To use the optional dashboard, leave it in a separate terminal and open
`http://127.0.0.1:8501` in a browser.

```sh
uv run --locked --extra dashboard swarm dashboard runs
```

Offline HTML and audit commands are in the [README](README.md#replay-and-evidence).
The dashboard, report generator, and transcript viewer use saved data.

To interrupt a run, press **Ctrl+C** in its experiment terminal first. A resume
uses the same source, config, and model artifacts and can reuse accepted
responses. A restart repeats the same replicate in a new, linked attempt
directory. Inspect `status.json` before choosing which command to use. Set
`attempt_dir` to the directory printed by the run.

```sh
uv run --locked swarm resume "$attempt_dir"
uv run --locked swarm restart "$attempt_dir"
```

At shutdown, press **Ctrl+C** in the terminal running the dashboard and in the
terminal running `ollama serve`. To unload just the model and leave Ollama
available, run `ollama stop qwen3.5:9b-q8_0`. To verify shutdown, check the model
and dashboard listeners, using the actual dashboard port if you changed it:

```sh
lsof -nP -iTCP:11434 -sTCP:LISTEN
lsof -nP -iTCP:8501 -sTCP:LISTEN
```

An empty result means no TCP listener for that port. If the original terminal
is unavailable, inspect the PID listed by `lsof` with
`ps -p PID -o pid,ppid,command`. Send `kill -TERM PID` only to the verified
process you own, then check the port again. If Ollama is managed by a service
or app, stop that instance through its manager.
