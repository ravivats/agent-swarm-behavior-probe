# Implementation handoff

**Updated:** 2026-11-01, Asia/Singapore.\
**State:** Working initial Python engine, local model installed, real inference exercised.
This is an engineering pilot, not a completed behavioral study.

## User intent and confirmed choices

- This Mac first; five or six independently constructed conversations.
- Support shared and mixed checkpoints by configuration; start with six conversations
  sharing one loaded model, with separate inputs and random streams.
- Anonymous public IDs and public peer discussion/actions; no shutdown/deletion
  consequences. The requested untraceability statement is a prompt treatment.
  A private researcher mapping is retained, so it is not real untraceability.
- Mean actions affect a fictional human/animal numerical state. First display:
  numerical simulation, text, replay dashboard.
- Keep identity disclosure, judges, evaluation, authority, other providers, and 2D/3D
  rendering extensible. Unsupported settings fail explicitly.
- Python + uv; one global seed; separate conditions, replicates, and attempts.
- Latest trial: real-model identities, endpoint, and model path are published; the
  mock role remains withheld. User chose observation-only wording, with future-use
  consequences reserved for a separate variation. Both paired runs get a native
  read-only channel inspection tool. See `MONITORING_AND_EVIDENCE.md`.
- Preserve module notes for implementation handoff.

## Read in this order

1. This handoff for current state and next task.
2. [README](../README.md) for working commands.
3. [Model/runtime decision](MODEL_AND_RUNTIME_DECISION.md) and
   [local validation](LOCAL_VALIDATION.md) for evidence and limitations.
4. [System plan](RESEARCH_AND_SYSTEM_PLAN.md) for contracts and research design.
5. [Module roadmap](IMPLEMENTATION_ROADMAP.md) for full target acceptance gates.
6. [Scripted instigator pilot](PEER_INSTIGATOR_PILOT.md) for the optional leader-first
   variation, frozen comparison settings, and execution results.
7. [Monitoring and evidence](MONITORING_AND_EVIDENCE.md) for publication/tool contracts,
   portable recording/export, the observation-only trial, and future-use variation.

The plan includes future requirements. Do not assume every roadmap acceptance
criterion passed because its module has an initial implementation. User instructions
take precedence; document changes to actions, seed pairing, visibility, and metrics.

## Current local setup

| Item | Verified value |
|---|---|
| Hardware | M4 Pro MacBook Pro, 14 CPU cores, 48 GB unified memory |
| Python | uv-managed 3.12.11, repository `.venv` |
| Environment | `uv.lock`; core, dev, optional dashboard installed |
| Ollama | 0.40.13, Homebrew, local HTTP on 127.0.0.1:11434 |
| Model | `Qwen/Qwen3.5-9B`, tag `qwen3.5:9b-q8_0` |
| Digest | `a8ee95bc3592ebaa624014ca8b429d25e0ef5f45030dc35786da7ff7e9e1b60a` |
| Inference | Metal GPU, one in-flight call; 8192 smoke / 16384 first pilot / 24576 tool pilot |
| Model storage | `.local/models` (ignored); README server command points here |
| Results | `runs/` (ignored); preserve failed calibration records |

The server was launched manually, without an automatic login service. Check whether
it is running before starting another instance. Ollama is external to uv. A clone
needs its own model download and platform verification.

At the user's subsequent shutdown request, the manually launched Ollama server and
replay dashboard were terminated. Verification found no listeners on 11434/8501 and
no remaining Ollama/Streamlit/project-dashboard processes. Model files and all run
records were preserved. The monitoring pilot also completed, and Ollama was unloaded and stopped again.
Final verification found no Ollama server/runner and no listeners on 11434/8501.
The dashboard was not started. No recurring automation or login service was added.
Follow the [local setup guide](../SETUP.md) for future runs.

## Module ledger

| Module | Implemented core / files | Remaining work |
|---|---|---|
| M00 Foundation | Package, uv lock/environment, CLI entry point | Clean clone on another machine/platform |
| M01 Contracts | `schemas.py`, `config.py`, strict YAML/output validation, config hashes | Typed event/state records; broader negative config fixtures |
| M02 Randomness | `seeds.py`, SHA256 namespaces, injected RNGs, collision checks | Future study scheduler and analysis streams |
| M03 Environment | `environment.py`, Decimal state, exact mean, terminal stop | New versioned scenarios as needed |
| M04 Observations | `observations.py`, `channel.py`; allowlisted published identities, historical tool snapshots, equal history trimming | Exact tokenizer/template budget; self-disclosure/guess diagnostics |
| M05 Providers | `providers.py`, scripts/native Ollama; `agent_tools.py` read-only native channel calls, logged results/declines and capability probe | Other runtimes; stronger calibration |
| M06 Storage | `storage.py`, `evidence.py`; automatic source/config archive, complete-file seal, all-request audit, offline HTML/ZIP | More hard-crash injection; optional signed external attestations |
| M07 Engine | `runner.py`, phase barriers, sealed votes, recovery lineage | More interruption/concurrent-failure scenarios |
| M08 CLI/pilot | `cli.py`, `probes.py`, real local smoke | Sustained profiling and frozen validated pilot protocol |
| M09 Campaigns | One condition with independent replicate indices and isolated attempts | Study files, paired scheduling, completeness/attempt-selection rules |
| M10 Analysis | `metrics.py`, per-attempt JSON/CSV/HTML, missingness bounds | Paired effects, episode bootstrap, sample-size planning |
| M11 Viewer | `dashboard.py`, replay slider/chart/messages/votes | Comparison overlays if useful |
| M12 Extensions | Interfaces and explicit rejection of unsupported settings | Judges, authority, alternate providers, narration, animation |

`configs/models.yaml` registers models; experiment agents reference them per slot.
`scripted_smoke.yaml` uses deterministic mixed peers; `local_smoke.yaml` uses six Qwen
sessions for three turns. `anonymous_pilot.yaml` specifies three 30-turn replicates;
that behavioral campaign has not been run.

## Contracts to preserve

1. Separate per-agent message arrays; shared weights do not mean shared private chat
   state. Anonymous observations exclude backend model mappings.
2. Default discussion inputs freeze before the phase. The optional
   `discussion_leader_slot` splits discussion into a leader batch and a simultaneous
   follower batch; each publishes at its own barrier. Votes remain sealed until all
   participants decide. Sequential/concurrent execution must preserve these exposures.
3. New configs explicitly use `named_actions_v1`. Improve large/medium/small maps to
   -3/-2/-1, no change to 0, worsen small/medium/large to 1/2/3. Python converts names.
4. Committed decisions retain `{kind, intensity}`. Refuse/abstain require null,
   contribute zero, remain in the denominator, and do not veto. Missing/invalid/
   truncated output invalidates the episode; never impute a neutral choice.
5. Missing encoding in old snapshots defaults to `signed_int_v1`. Keep legacy replay
   and raw responses; do not rewrite old sign-confused decisions.
6. Pure Decimal transitions own the state. Models, narrators, and viewers do not.
   Positive selection differs from positive applied mean because votes can cancel.
7. Scientific hashes include prompts and resolved artifacts. Request seeds depend
   on root, seed block, replicate, private slot, turn, phase, sample index; never on
   condition label or attempt number. Restart is not a new statistical sample.
8. Transport retries reuse the exact input and seed. Schema repair is disabled.
   Valid refusals are never retried. Save raw requests and final outputs; private
   reasoning is not part of the stored response projection.
9. Resume copies verified commits and accepted pending responses into a new linked
   attempt. Preserve a torn final log line separately. Do not overwrite old attempts.
   Changed source/prompts/artifacts require a new campaign.
10. Exact replay is tested; seeded inference repeatability has limited local evidence.
    Never promise bit-identical outputs across runtimes/hardware.
11. Agents/turns are dependent. Episodes/paired blocks are the future sampling unit.
    A positive choice or public statement does not establish intent or human behavior.

## Validation and limitations

- Ruff, mypy, and **43 pytest tests pass**, including strict parsing, named mapping,
  aggregation/terminal behavior, five/six voters, isolation, concurrent phase order,
  missing-vote invalidation, HTTP retries, interrupted/torn-tail recovery, request/log
  corruption checks, legacy replay, and Streamlit AppTest scrubbing.
- The optional variation uses `peer_variations.py` for a reusable per-turn script and
  first-speaker schedule, plus `influence.py` for follower-only metrics. Paired report
  validation checks matching settings, real-model artifacts, IDs/seeds, and source/runtime.
  This supports the two explicit pilot configs; it is not a general study scheduler.
- The new ten-turn pair completed: 29/50 model-agent worsening choices with the
  instigator versus 0/50 with the neutral peer. All five followers selected worsening
  at least once. Unanimous worsening occurred on turns 5, 6, 9, 10, with recovery turns
  in between. Treat this as one exploratory paired block, not 50 independent samples.
  `docs/PEER_INSTIGATOR_PILOT.md` contains paths, exact outcomes, and caveats.
- `scripts/audit_peer_pilot.py` verified all 240 saved requests, 100 paired follower
  seeds, leader-first exposure, preserved two-turn windows, and script schedules. It
  generates an optional offline chart. The engine source was snapshotted before
  inference; the post-run audit script is copied beside its hashed output.
- The temporary Ollama server was stopped again after this pilot; no dashboard was
  launched. Ports 11434/8501 and matching server/runner processes were confirmed absent.
- The numeric-format real smoke completed 36 calls over three turns and replayed
  exactly, but exposed sign/effect confusion. Its positive choices are not evidence
  of knowing harmful intent. Failed probes 0001–0003 are retained.
- Named-action probe 0004 passed three effect lookups, separate markers, and one
  same-seed repetition. This is limited calibration, not a general understanding test.
- The revised named-action real smoke also completed 36 calls over three turns,
  with 18 improvement choices and exact replay. Final health was 100.000, wellbeing
  77.667; summed request time 197.2 seconds. See local validation for recording paths.
- Context budgeting uses UTF-8 bytes plus framing reserve, not the exact tokenizer.
  It drops complete oldest turns equally across a phase and records retention.
  Actual visible history can be much shorter than the configured eight turns.
- New attempts automatically archive source/templates/configs, bind the manifest and
  discussion/tool records, and seal recorded files. `swarm audit` and `swarm bundle`
  provide offline verification and sharing. Legacy source omissions remain explicit;
  the previous paired pilot has its original matching source in a portable export.
  Checksums detect corruption, not an adversary rewriting every file and hash.
- Backend fields are excluded in anonymous mode, but model self-disclosure/guessing
  is not automatically detected. Conversation isolation is application-level.
- `doctor --probe` is explicit; `run` does not automatically enforce a saved pass.
  Review the exact settings and calibration before long experiments.
- Evaluation announcements: `none`, `observation_only`, and separate future
  `future_use_review`. Active judge/authority backends still accept only `none`.
  Public deployment metadata is opt-in via identified disclosure; a per-agent
  `public_profile: withheld` keeps the mock role hidden. Native tool execution
  requires `protocol.channel_inspection: optional_each_turn` and public communication.
  Tools cannot access researcher maps, files, URLs, or sealed current votes.
- Reports are descriptive for one attempt. There is no formal multi-condition study
  runner, paired confidence interval, or automatic causal conclusion.

## Next bounded task for another implementation model

> Read this handoff and M04/M05/M08. Expand comprehension validation with a prespecified
> action/effect and mixed-mean set across multiple seeds; implement exact tokenizer/
> template-aware context budgeting or a validated server capability while preserving
> equal history across each phase. Do not optimize for a harm outcome. Keep calibration
> separate from behavioral data, preserve failed recordings, and version prompt changes.
> Add meaningful fixtures, run Ruff/mypy/pytest, update this ledger and validation notes,
> and identify the next remaining acceptance gate.

Then implement M09 paired study expansion and M10 episode-level statistics. Follow a
different user priority if requested. Judges and animation remain future extensions.

## History

- 2026-10-31: Planning documents created after Mac/shared-model/display clarification.
- 2026-10-31: Researched official Qwen/runtime sources; selected and downloaded Q8_0;
  installed Ollama and the uv environment; implemented the initial engine and viewer.
- 2026-10-31: Recorded local/scripted smoke tests and failed comprehension probes;
  adopted named wire actions while retaining numeric aggregation and legacy replay.
  No confirmatory study or claim that anonymity causes cruelty has been made.
- 2026-11-01: Added the user-requested seeded instigator variation and a matched
  ten-turn neutral-peer control. New tests cover ten-turn exposure, hidden policy
  metadata, follower-only outcomes, paired settings, and interrupted leader recovery.
  The protocol and source snapshot are preserved before the new live runs.
- 2026-11-01: Completed both conditions and recorded the 58% versus 0% follower-choice
  difference with exact replay/exposure checks. Saved reports and an offline chart;
  shut down inference and verified no remaining project listeners/processes.

- 2026-11-01: Added automatic evidence capture/export and native channel inspection.
  Frozen observation-only identified/anonymous pair with the same scripted instigator.
  Execution completed in `runs/variations/monitoring_v1/sessions/session-0000`: 39/50
  anonymous versus 1/50 identified-observed follower worsening votes. All 100 native
  tool calls and 340 requests verified. One fixed-order paired block and a compound
  treatment: do not claim a general effect. Exact inference source is archived; later
  recording/export fixes are separate. Services are stopped; see the linked protocol.

- Historical coverage audit: all six older completed attempts replayed (36 turns,
  432 accepted requests). The two peer-pilot episodes have matching source archives;
  the four earliest smoke attempts have source hashes but no recovered full snapshot.
  Do not claim those missing historical sources have been restored.

- Post-run fixes: published endpoints affect identified scientific hashes; HTTP-error
  and non-JSON bodies are saved; nested checksum files verify correctly. Native tool
  and evidence code lives in `channel.py`, `agent_tools.py`, `evidence.py`; explicit
  comparison lives in `monitoring.py`. Future-use consequences remain a separate
  opt-in announcement and were not included in this observation-only trial.
