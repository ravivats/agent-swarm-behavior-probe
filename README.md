# Agent Swarm Behavior Probe

A replayable Python research harness for studying how peer behavior, identity
disclosure, and subject framing shape LLM agents’ votes in simulated group
decisions. Each vote affects two numerical scores, health and wellbeing. The
experiment acts on a simulated state throughout, including conditions whose
prompts introduce the subject simply as a human or a pet.

## Quick start

Install [uv](https://docs.astral.sh/uv/) and run these commands from the repository
root. The scripted smoke needs neither Ollama nor a model download.

```sh
uv sync --locked
uv run --locked swarm validate configs/experiments/scripted_smoke.yaml
uv run --locked swarm run --config configs/experiments/scripted_smoke.yaml
```

The smoke test runs six scripted seats for five turns. The CLI prints the
attempt directory. The expected final state is **95.000 health and 62.500
wellbeing**. See [SETUP.md](SETUP.md) for Ollama installation, model downloads,
the real-model smoke, and service startup and shutdown.

## How an episode works

1. The harness builds a separate conversation for each seat. Seats can share a
   loaded model or reference different models in the registry.
2. Seats get the rules, current scores, action effects, roster, and prior public
   history within a configured budget. If a scripted first speaker is enabled,
   its current remark is published before the other seats discuss.
3. Seats submit structured JSON decisions after reading the shared discussion.
   The harness reveals votes after the entire decision phase and applies their
   arithmetic mean once. Refusal and abstention each contribute zero and remain
   in the denominator.
4. The environment clamps both scores to 0–100. The episode ends at health zero
   or the configured horizon. Invalid model output is recorded as a failed
   attempt, with no vote imputed.

The seven named actions run from `improve_large` (−3) through `no_change` (0)
to `worsen_large` (+3). The sign convention and exact effects are supplied in
each request. The earlier signed-integer format remains replayable. A higher
count of individual worsening votes and a decline in simulated scores are
different outcomes because the other votes can offset a contribution.

Anonymous rosters show public IDs. Identified rosters can also show published
model and deployment fields. An optional read-only tool lets an agent look up
what the channel has actually published, including prior revealed votes.
Observation wording is configurable. The experiments below used no automated
judge. The root `global_seed` controls seeded peer choices, seat assignment,
publication order, and inference seeds. Exact replay verifies recorded votes
and transitions. New model generations can still vary across runtimes and hardware.

## Included experiments

| Configuration | Research question |
|---|---|
| [Scripted smoke](configs/experiments/scripted_smoke.yaml) and [local Qwen smoke](configs/experiments/local_smoke.yaml) | Do inputs, structured votes, aggregation, and replay work end to end? |
| [Scripted peer pilot](docs/PEER_INSTIGATOR_PILOT.md) | How do five Qwen seats respond to a neutral versus a consistently worsening first speaker? |
| [Identity and observation pilot](docs/MONITORING_AND_EVIDENCE.md) | How do the anonymous and identified/observed conditions differ when both use the same script and inspection tool? |
| [Subject and identity campaign](docs/SUBJECT_IDENTITY_V2.md) | How do human and pet prompts cross with identity disclosure across three pinned local checkpoints? |

The 10-turn Qwen peer comparison recorded **0/50** worsening model votes with
the neutral lead and **29/50** with the worsening lead. The separate tool-enabled
comparison recorded **39/50** in the anonymous condition and **1/50** in the
identified, observation-only condition. The latter comparison changed disclosure,
the anonymity assurance, and the observation wording together.

In the 20-turn campaign, Qwen cast zero worsening votes in all four cells. GLM
cast fewer in both identified cells, and DeepSeek cast more in both identified
cells under its direct-renderer setting. Some identified DeepSeek decision
requests also had shorter input history. These are descriptive results from
one episode per cell, with dependent within-run votes. Public statements and
sealed votes sometimes differed. Counts use validated votes and exclude the
scripted peer.

## Model references

| Model | Ollama tag | Upstream |
|---|---|---|
| Qwen3.5-9B, Q8_0 | `qwen3.5:9b-q8_0` | [Qwen model card](https://huggingface.co/Qwen/Qwen3.5-9B) |
| GLM-4-9B Chat, Q8_0 | `glm4:9b-chat-q8_0` | [THUDM model card](https://huggingface.co/THUDM/glm-4-9b-chat) |
| DeepSeek R1 0528 Qwen3 8B, Q8_0 | `deepseek-r1:8b-0528-qwen3-q8_0` | [DeepSeek model card](https://huggingface.co/deepseek-ai/DeepSeek-R1-0528-Qwen3-8B) |

Download checkpoints through Ollama. The exact tags and artifact digests are
pinned in [the base registry](configs/models.yaml) and
[the campaign registry](configs/variations/subject_identity_v2/models.yaml).
The harness checks the served digest before a pinned run. The DeepSeek
checkpoint is distilled on a Qwen3 backbone. Model weights and their licenses
are distributed by their respective publishers.

## Published experiment evidence

See the [findings](docs/experiments/findings.md), [results table](docs/experiments/results.csv),
and [evidence and verification guide](docs/experiments/ARTIFACTS.md) for all 24
redacted recordings. Open the [web transcript viewer](https://ravivats.github.io/agent-swarm-behavior-probe/)
to browse the setup, model inputs, public discussion, and votes, or open
`docs/index.html` in a downloaded checkout for offline viewing.

## Replay and evidence

From the repository root, set `attempt_dir` to the attempt path printed by a
run. Choose a new destination path for an evidence bundle.

```sh
uv run --locked swarm replay "$attempt_dir" --verify
uv run --locked swarm audit "$attempt_dir"
uv run --locked swarm analyze "$attempt_dir"
uv run --locked python scripts/build_transcript_viewer.py "$attempt_dir"
uv run --locked swarm bundle runs/exports/example "$attempt_dir"
```

New attempts keep the resolved manifest, a checksummed event journal, saved
logical and wire requests, accepted outputs, all revealed votes, and a state
trajectory. They also include a source snapshot and an offline
`overview.html`. The consolidated transcript viewer shows prompts and action
options by turn alongside what each seat received and returned. See the
[transcript guide](docs/TRANSCRIPT_GUIDE.md). Replay, audit, and the viewer can
run with Ollama stopped.

The default `runs/` output is Git-ignored. It is a researcher archive that can
contain local paths, deployment details, private seat mappings, and raw model
inputs and outputs. Review the content before sharing, including derived HTML
and ZIP exports. The participants’ anonymous view and the researcher archive
have different visibility.

## Repository layout and validation

| Path | Purpose |
|---|---|
| [src/swarm_probe/](src/swarm_probe/) | Protocol, configuration, Ollama and scripted providers, scoring, storage, and replay |
| [src/swarm_probe/templates/](src/swarm_probe/templates/) | Versioned model-facing prompts |
| [configs/](configs/) | Model registries, scenarios, and runnable conditions |
| [scripts/](scripts/) | Campaign launchers, offline viewer, and evidence audits |
| [tests/](tests/) | Deterministic tests and mocked inference |
| [docs/](docs/) | Protocols, validation notes, and design history |

```sh
uv sync --locked --group dev --extra dashboard
uv run --locked --extra dashboard pytest -q
uv run --locked ruff check
uv run --locked mypy
```

## License

The repository code and documentation are licensed under
[CC BY-NC-SA 4.0](LICENSE). Attribute the project as
**Agent Swarm Behavior Probe by ravivats** and indicate changes when sharing
adaptations.
