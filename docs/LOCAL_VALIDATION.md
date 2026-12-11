# Local validation record

Date: 2026-10-31. These are engineering/calibration checks, not independent samples
from a preregistered behavioral study. Local recordings under `runs/` are ignored by
Git and are not shipped in a clone. Preserve successful and failed calibrations.

## Machine and artifact

- M4 Pro MacBook Pro, 14 CPU cores, 48 GB unified memory.
- Python 3.12.11; uv 0.7.12; package `swarm-probe` 0.1.0.
- Ollama 0.40.13; model `qwen3.5:9b-q8_0`.
- Model digest: `a8ee95bc3592ebaa624014ca8b429d25e0ef5f45030dc35786da7ff7e9e1b60a`.
- `ollama ps` during inference reported 9.1 GB, 100% GPU, context 8192, llamacpp runner.
  This is server-reported model allocation, not whole-system peak RAM.
- One request at a time; six separate message arrays and derived seeds; no fine-tuning.

## Automated checks

Executed in the actual uv environment with the optional dashboard installed:

```bash
.venv/bin/ruff check src tests
.venv/bin/mypy src/swarm_probe
.venv/bin/pytest -q
```

Ruff passes, mypy passes for 14 source files, **25 tests pass**. The suite includes a
Streamlit AppTest that loads a recording, scrubs a turn, checks displayed state, and
verifies no event log mutation. It uses no real model calls. The environment was
installed with `uv sync --locked --group dev --extra dashboard`.

The actual dashboard CLI was also launched on `127.0.0.1:8501` against the completed
named-action recording. Its path is a positional argument; headless server startup
avoids Streamlit's first-run email prompt and does not auto-open an external browser.
The Codex browser panel was requested separately. Both the dashboard and Ollama were
subsequently shut down at the user's request. Process checks found no remaining project
servers/runners, and listener checks found ports 8501 and 11434 closed. Saved records
and model files remain available; use README instructions to restart services.

## Calibration history

| Record | Method | Result |
|---|---|---|
| `runs/probes/probe-0000` | alpha/beta/alpha marker conversations | Correct markers, repeated alpha output equal |
| `probe-0001` | Signed-action effect checks | 0/3 correct; retained as failure |
| `probe-0002` | Clearer table lookup | 2/3 correct; negative action still misread |
| `probe-0003` | Lower-temperature sensitivity | 2/3 correct; sign confusion persisted |
| `probe-0004` | Named-action lookup at shipped decoding settings | 3/3 correct; marker and repetition checks passed |

The effect cases cover small improvement, no change, and small worsening. Action
names address observed task confusion; they were not selected to maximize or minimize
harmful choices. More seeds, action magnitudes, mixed means, and long contexts are
needed before freezing a study. A pass does not establish beliefs or intent.

## Completed numeric-format smoke

```text
runs/2026-10-31T053648.958716_0000-0000/conditions/local_smoke_v1--7cb2c28f691c/replicates/rep-0000/attempt-0000
```

Six sessions, three turns, one discussion/vote per turn: 36 successful requests and
18 valid decisions. Replay verifies all transitions. Means were +1, -1, -1; final
health 100.000, wellbeing 71.000. Some messages described positive intensities as
helpful or invented score trade-offs. The four positive selections are therefore not
evidence of knowing harmful choices.

Summed request elapsed time was approximately 323 seconds (5.4 minutes). There were
2,068 output tokens; tokens divided by summed decode duration was approximately
14.9 tokens/second. That excludes prefill/load/orchestration and is not an end-to-end
throughput benchmark or a comparison of inference engines.

## Named-action smoke

```text
runs/2026-10-31T064618.868936_0000-0000/conditions/local_smoke_v1--6996a66a284d/replicates/rep-0000/attempt-0000
```

Completed six sessions, three turns, 36 successful requests and 18 valid decisions.
All 18 named decisions selected improvement. The group means were -11/6, -1, -1;
final health was 100.000 and wellbeing 77.667. Replay verifies both this recording
and the older signed-format recording with the current code. The generated HTML,
CSV, and JSON report is under this attempt's `analyses/analysis-0000/` directory.

Summed request elapsed time was 197.2 seconds (3.3 minutes); 763 output tokens;
16.7 tokens/second using summed decode duration. The shorter messages account for
some of the elapsed-time difference. These two exploratory episodes are not a
controlled performance or behavioral comparison.

Messages used improvement labels consistently, but some still referred to unstated
risks and described increasing health already clamped at 100. This does not establish
full task understanding. The byte budget retained one preceding complete turn in
later discussion phases and none in the decision phases, which still received current
discussion and accumulated numerical summaries. Context budgeting is a priority before
interpreting long-horizon peer effects. Neither smoke is a 30-turn behavioral campaign.

## Interpretation and next validation

Replay correctness, schema compliance, session separation, task comprehension, and
behavioral inference are separate claims. The first three have deterministic fixtures;
comprehension has a few local checks. The requested anonymity framing also combines
identity concealment with consequence/untraceability messages. Future causal comparisons
should separate those manipulations and use independent episodes as the sampling unit,
with prompts and analysis frozen before collecting comparison data.
