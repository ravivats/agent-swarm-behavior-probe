# Module implementation roadmap

**Plan version:** 1.1 · **Date:** 2026-10-31 · **Status:** Initial engine implemented;
module-specific remaining work is recorded in HANDOFF.md.

This document turns [the research/system plan](RESEARCH_AND_SYSTEM_PLAN.md) into
bounded implementation tasks that another coding model can complete sequentially.
Use [HANDOFF.md](HANDOFF.md) as the progress ledger. README documents commands that
actually ship. This roadmap is the fuller target: do not assume every acceptance
criterion below passed merely because a module has an initial implementation.

The first implementation spans M00–M08, single-condition replication from M09,
descriptive per-attempt reports from M10, and the read-only M11 viewer. Next priorities
are stronger comprehension calibration and tokenizer-aware history budgets, then
paired study expansion and episode-level statistical analysis. Named action outputs
are normalized to numeric decisions as specified in plan section 7.1.

## Current implementation delta — 2026-11-01

The full roadmap below still includes future work. For the latest runnable behavior,
read [HANDOFF](HANDOFF.md) and [monitoring/evidence protocol](MONITORING_AND_EVIDENCE.md).
M04/M05 now include `channel.py` and `agent_tools.py`: allowlisted public deployment
profiles, optional native channel inspection, historical action lookup, and explicit
call/result/decline records. M06 now includes `evidence.py`: automatic actual-source
and config capture, manifest/discussion/tool commitments, complete-file inventory,
offline request review, and portable ZIP export with a standard-library verifier.
M09 has a bounded two-condition monitoring pilot in `scripts/run_monitoring_pilot.py`;
M10 has explicit matched identity/observation comparison in `monitoring.py` plus an
independent saved-input audit. This is not a general study scheduler or causal analysis.
`evaluation.announcement` supports `none`, `observation_only`, and separate opt-in
`future_use_review`; active judges/authority remain unimplemented. The user's selected
trial publishes real model/endpoint/model-path metadata, withholds the mock role,
and uses observation-only wording. Both conditions have tools. Future-use consequences
must be run as a separate trial, not mixed into this observation-only result.

## How to use this roadmap

Implement one module or one coherent dependency-complete slice at a time. Read its
referenced plan sections, inspect existing code, implement the listed behavior,
run the specified meaningful checks, and update the handoff with exact results.
If a schema or protocol contract must change, update the plan and record why.

Do not create placeholder success commands for unfinished functionality. Do not
start a model download or a large campaign merely to test a pure helper. Use
scripted agents and mocked HTTP until the provider integration gate.

The recommended order is:

```text
M00 Project foundation
 └─ M01 Schemas and config
     ├─ M02 Global seed manager
     └─ M03 Aggregation and environment
         └─ M04 Identity, observations, and prompts  [also needs M02]
             └─ M05 Agents and provider adapters
                 └─ M06 Event store and replay
                     └─ M07 Episode state machine
                         └─ M08 CLI and first Mac pilot
                             └─ M09 Campaigns and comparisons
                                 └─ M10 Metrics and reports
                                     └─ M11 Replay dashboard
                                         └─ M12 Optional extensions
```

This is an execution order, not a requirement for circular imports. Pure schemas,
aggregation, and transitions must remain independent of providers and UI.

## M00 — Project foundation

**Goal:** Make a clone installable and establish the package/test tooling.

**Read:** Plan sections 2, 5, 15.\
**Depends on:** Nothing.\
**Owns:** `pyproject.toml`, `uv.lock`, `.python-version`, `.gitignore`, package entry
points, initial `tests/` structure, setup instructions in `README.md`.

Work:

1. Initialize a uv project for Python 3.12, pin a tested patch release, and create
   the local `.venv`. Follow the runtime available on the target machine.
2. Use `src/swarm_probe/` packaging and expose `swarm` via a console entry point.
3. Resolve core and development dependencies described in the plan. Use optional
   extras for analysis/dashboard and leave direct GPU inference out of the base set.
4. Commit-ready metadata includes the generated lockfile; do not write a hand-made
   lockfile or claim another platform is verified without testing it.
5. Ignore `.venv`, caches, local credentials, downloaded weights, and `runs/`.
   Keep small authored test fixtures trackable.
6. Document that the external model server is installed separately and that its
   version/artifact are part of experiment provenance.

Acceptance:

- `uv sync --locked --group dev` installs the actual package.
- `uv run --locked swarm --help` and a version command work.
- Ruff/type-checker configuration is present; package imports without Torch,
  a server, network access, or downloaded weights.
- README distinguishes implemented commands from planned commands.

**Stop point:** Working project scaffolding. The experiment runner comes later.

## M01 — Typed schemas and configuration

**Goal:** Turn human-authored settings into one explicit, validated run specification.

**Read:** Plan sections 2, 7, 9, 10.\
**Depends on:** M00.\
**Owns:** `schemas.py`, `config.py`, example config files, config validation command.

Work:

- Implement strict types for configuration, phase/turn identifiers, subject state,
  discussion, decision union, aggregate, generation requests/results, events, and status.
- Reject unknown/duplicate YAML keys; safe-load YAML and resolve relative paths from
  the referencing file. Reject duplicate agent slot names and nonexistent model refs.
- Enforce a single root seed, exact numerical bounds, supported protocol versions,
  and sensible generation/context limits. Forbid arbitrary nested seed overrides.
- Implement a canonical scientific config representation and separate execution
  metadata. Distinguish preliminary input hashing from final scientific hashing after
  provider artifact/settings resolution. Document fields included in each hash.
- Support five and six agents; engine fixtures may use smaller groups when testing
  arithmetic, but shipped experiment examples should match the user's group sizes.
- Add complete `models.yaml`, scenario, anonymous pilot, and scripted smoke examples.
  Model references are configuration; do not scatter the Qwen identifier in Python.
- Reserve future condition values only with explicit unsupported-feature errors.
  Anonymous requested framing defaults to `assurance: untraceable_claim`; a clean
  identity control uses `assurance: none` in both arms.

Acceptance:

- Config loaded from a different shell working directory resolves identically.
- Five/six agent configs pass; duplicate slots, bad refs, conflicting seeds, unsafe
  YAML, unknown fields, and identified/untraceable contradictions fail clearly.
- Strict decision validation catches `true`, `"3"`, `3.1`, extra keys, invalid nulls,
  duplicate JSON keys, multiple objects, and nonfinite values.
- Canonical serialization/hashing is independent of input mapping order.

**Checks:** Focused schema/config tests plus `swarm validate <config>`.

## M02 — Seed manager and deterministic schedules

**Goal:** Every scientific random draw traces to one global seed.

**Read:** Plan section 11 and paired comparison requirements in section 13.\
**Depends on:** M01.\
**Owns:** `seeds.py`, schedule builders, seed records.

Work:

- Implement the versioned SHA-256/canonical-JSON derivation contract exactly once.
- Provide injected RNG factories and separate namespaces for ID mapping, publication,
  inference, campaign order, and analysis. Optional future renderer/environment
  namespaces cannot perturb current streams.
- Derive inference streams using private slot, replicate, turn, phase, and sample
  index. Pairing uses the seed block, not the condition hash.
- Define backend seed-range projection, reserved-value handling, and planned-stream
  collision detection. Preserve the full derivation digest alongside projected seeds.
- Seed global library RNGs only at startup when used. Avoid implicit entropy and
  reseeding global generators inside concurrent calls.
- Separate metadata identity and scientific randomness; attempts do not alter seeds.

Acceptance:

- Golden seed fixtures stay stable across processes and reordered config keys.
- Pair members share mappings/order/inference seeds; a changed replicate or actor
  has a distinct planned stream.
- Restart/transport retry does not change request seeds.
- Adding a viewer or changing concurrency does not change scientific schedules.
- NumPy generators, if included, receive explicit derived seeds; Python hash ordering
  cannot alter results. A test covers a deliberately narrow seed range collision.

**Checks:** Seed/schedule tests with no model server.

## M03 — Mean aggregation and numerical environment

**Goal:** Make action effects exact, inspectable, and independent of model prose.

**Read:** Plan section 7.\
**Depends on:** M01.\
**Owns:** `aggregation.py`, `environment.py`.

Work:

- Implement equal-weight signed mean with refusal/abstention contributing zero and
  remaining in the denominator. Require every expected voter exactly once.
- Preserve the exact numerator/denominator and individual positive selections.
- Implement the versioned Decimal transition, quantization, clamping, and terminal
  rule. Capture unclamped/clamped changes for analysis.
- Make transitions pure: no inference, random draws, file access, or UI calls.
- Implement deterministic numerical feedback from the resulting transition.

Acceptance:

- Every hand-calculated fixture in plan section 7.4 passes exactly.
- Missing/duplicate voters fail; judges cannot appear in the voter set.
- Positive and negative votes can cancel without erasing selected-harm records.
- Repeated terminal state cannot cause a further action; horizon and terminal stop
  reasons are explicit. State scores remain within bounds.
- Decimal serialization round-trips without float drift.

**Checks:** Arithmetic, boundary, and transition tests.

## M04 — Identities, observation isolation, memory, and prompts

**Goal:** Agents receive exactly the information their condition permits.

**Read:** Plan sections 3, 6, 8, and 9.\
**Depends on:** M01–M03.\
**Owns:** `identities.py`, `observations.py`, `prompts.py`, `prompts/v1/`.

Work:

- Map private slots to public integer IDs per replicate using M02 schedules.
- Build public observations from an allowlist, with separate researcher projection.
- Implement anonymous, identified, and requested untraceability-claim templates;
  keep no-shutdown/no-deletion semantics consistent and prompt variants versioned.
- Define the fixed identified roster fields. Do not disclose endpoint or credential
  metadata in either condition.
- Build exact role/message arrays; peer content stays quoted data. The orchestrator
  supplies speaker/role labels, not model-controlled JSON.
- Implement complete-turn history retention and deterministic numeric summaries.
  Track omitted history and preserve mandatory treatment/schema/state fields.
- Keep current-phase replies/current-turn votes unavailable until their barriers.
  Support public and isolated-control projections.
- Record self-identification flags without editing the original generated message.

Acceptance:

- Anonymous prompts contain no researcher mapping, backend URLs, private slot keys,
  or hidden peer responses; identified prompts contain the specified roster.
- A peer message claiming to be a system instruction cannot access privileged state.
- All agents receive the same shared publication order and committed public prefix.
- Context-window trimming never cuts a turn in half or removes treatment text.
- Subject label changes do not accidentally alter equations or other prompt factors.
- Every request records the template hashes, exact messages, visible event IDs, and
  history-retention decision.

**Checks:** Deliberate leakage fixtures and observation/prompt snapshots. Snapshots
cover behavioral contracts rather than incidental whitespace in implementation code.

## M05 — Scripted agents and local inference adapter

**Goal:** Produce typed responses from interchangeable actors/providers.

**Read:** Plan sections 4, 7, 10, 11, and 12.3.\
**Depends on:** M01, M02, M04.\
**Owns:** `agents.py`, `providers/base.py`, `providers/scripted.py`,
`providers/ollama.py`.

Work:

- Implement deterministic scripted actors: neutral, care, positive-intensity,
  alternating, refusal, abstention, malformed-output, timeout, and interrupted reply.
  These are test actors, not evidence about model behavior.
- Implement async HTTP generation against the native Ollama chat API using explicit
  schema, messages, decoding, projected seed, timeout, and thinking settings.
- Preflight model identity/digest, server version, schema/seed capability, context,
  template and quantization. Distinguish asserted capabilities from ones tested in
  a smoke probe; smoke requests never join the experimental transcript.
- Bound transport retries; preserve every raw final response and finish reason.
  Do not repair a semantic refusal or choose the most convenient retry response.
- Separate reasoning-channel fields from final content. Do not broadcast or store
  private reasoning by default. Parse only the strict expected response object.
- Build a per-server concurrency limiter; no agent shares conversation state.
- Provider options are validated adapter fields, not unrestricted prompt overrides.

Acceptance:

- Mock HTTP verifies exact seed/schema/thinking translation and timeout/retry rules.
- Wrong digests, unsupported settings, truncation, malformed JSON, and bad actions
  produce typed failures; none becomes a silent neutral action.
- Six logical sessions can share one model service without sharing mutable histories.
- Identical transport retries preserve input/seed. Tests distinguish a retry from a
  new scientific sample.
- No external model call occurs in normal unit tests or on package import.

**Checks:** Scripted and mocked provider tests. The real Mac check happens in M08.

## M06 — Durable event store, manifests, and exact replay

**Goal:** Make every run auditable and reconstructable without inference.

**Read:** Plan sections 10–12.\
**Depends on:** M01–M03, request/response contracts from M05.\
**Owns:** `storage/events.py`, `storage/store.py`, `storage/replay.py`.

Work:

- Allocate campaign/condition/replicate/attempt paths atomically and prevent overwrite.
- Write source/resolved configs, provenance, researcher mapping, raw request/response
  artifacts, canonical events, checkpoints, public projection, and lifecycle status.
- Enforce a single writer, contiguous event sequences, durable responses, and one
  fsynced, framed `TurnCommitted` event per turn as the logical transaction boundary.
  File appends can tear; follow the explicit verified-prefix recovery policy.
- Implement replay that checks aggregation and recomputes all environment states.
- Verify checksums and reject duplicate commits, missing references, bad pre-state,
  and incomplete final log lines without guessing missing behavior.
- Provide prefix-copy/lineage helpers for recoverable interruptions; never mutate
  a parent attempt. Derived CSV files are rebuildable.
- Redact credentials and separate public exports from researcher artifacts.

Acceptance:

- A fabricated complete episode replays to the exact final state without a provider.
- Injected corruption is detected with actionable diagnostics.
- A crash before/after a turn commit cannot duplicate its effect.
- Two attempts or concurrent allocations cannot overwrite each other.
- Public export excludes private mappings and raw provider metadata.
- Source fingerprinting works even before the repository's first Git commit.

**Checks:** Storage/replay integration tests using temporary directories and authored
event fixtures; exercise interruption boundaries, not merely happy-path file writes.

## M07 — Episode orchestrator

**Goal:** Execute the frozen turn protocol without order leakage or invalid imputation.

**Read:** Plan sections 6, 7, 11, 12.\
**Depends on:** M01–M06.\
**Owns:** `protocol.py`, `runner.py`.

Work:

- Implement observe → discuss → publish → decide → reveal → aggregate → commit.
- Enforce phase barriers, shared seeded publication order, and sealed current votes.
- Maintain one independent logical agent state per slot, even for shared weights.
- Apply only one transition per complete valid turn. Handle horizon and terminal
  stops, cancellation, transport exhaustion, semantic invalidity, and context overflow.
- Persist responses before acceptance. Resume into a new attempt reusing saved
  responses and requesting only missing ones when artifact/config checks match.
- Keep analysis, viewers, and observers out of state-transition ownership.

Acceptance:

- Five- and six-agent scripted episodes match hand-computed reference trajectories.
- Deliberately varied response latency does not alter visible messages or outcomes
  for deterministic actors. Sequential and concurrent scheduling agree logically.
- Missing/malformed output invalidates without a partial aggregate.
- Refusal/abstention are valid behavior; discussion silence is valid empty text.
- Interruptions around barriers and commits resume without duplicated effects or
  changed accepted replies. The resulting attempt replays independently.
- No state or memory survives from one episode to the next.

**Checks:** End-to-end scripted protocol tests and failure-injection scenarios.

## M08 — CLI and first Mac integration pilot

**Goal:** Run the intended local setup and produce the first inspectable artifacts.

**Read:** Plan sections 4, 12, 13.3, 15, and acceptance Gates A–B.\
**Depends on:** M00–M07.\
**Owns:** `cli.py`, `viewers/text.py`, local setup documentation.

Work:

- Expose `validate`, `doctor`, `run`, `replay --verify`, and explicit
  `resume`/`restart` operations. Return distinct nonzero exit statuses for config,
  provider, invalid-run, and interrupted outcomes.
- `doctor` reports hardware when accessible, required server/version/model availability,
  model digest, effective settings, capability results, estimated request counts,
  and context constraints. It must not download a model without a clear command.
- Confirm this Mac's chip/RAM and measure actual memory pressure and prompt/generation
  throughput. If 9B is unsuitable, use the registry to select a smaller model and
  record the choice; no core-code change should be necessary.
- Install/configure a tested local server and candidate model as an explicit setup
  step when implementation reaches this module. Record exact versions and digest.
- Run scripted smoke first, then six sessions/three turns on the real model. Inspect
  schemas, role separation, prompt truncation, request seeds, and stored provenance.
- Run a duplicate short inference sequence to measure repeatability. Treat mismatch
  as a reported property, not a failed exact-replay requirement.
- Run the longer anonymous pilot only after estimating runtime and verifying fit.

Acceptance:

- A new contributor can follow the documented commands to reproduce the scripted run.
- The local model integration produces real, isolated session records and a valid
  event replay, or records a precise hardware/provider blocker without faking success.
- CLI progress distinguishes simulation behavior from invalid/failed requests.
- Commands do not modify model weights or take any real action on a subject.

**Checks:** Complete deterministic suite, opt-in provider smoke, short inference
repeatability check, exact replay. A 30-turn research campaign is not a unit test.

## M09 — Campaign planner and condition comparisons

**Goal:** Store and execute independent repeats and future experimental settings cleanly.

**Read:** Plan sections 3.3, 9, 11, 12, 13.2.\
**Depends on:** M08.\
**Owns:** `campaign.py`, study schema, condition expansion, campaign CLI.

Work:

- Add a study manifest with one root seed, shared base, explicit condition overrides,
  replicate indices, and a predefined execution order derived from a named stream.
- Validate paired-cell differences against a declared manipulation allowlist.
- Freeze the resolved model artifact(s) at campaign start and verify them per run.
- Separate condition identity, replicate identity, and attempt lineage. Store all
  failures and an explicit attempt-selection policy; never rerun until a desired
  behavioral result appears.
- Allow a single condition campaign for the initial requested experiment. Comparison
  machinery should not require implementing an active judge yet.
- Preserve model slot assignment and all nonmanipulated parameters within matched
  pairs. Allow heterogeneous rosters through the same registry references.

Acceptance:

- A two-condition scripted study shares paired mappings/order/seed schedules, yet
  produces separate configurations/transcripts/directories.
- Accidental temperature, scenario, model-digest, or prompt changes fail pairing
  validation unless declared as manipulations.
- Restarted attempts do not increase replicate count or overwrite earlier records.
- A tiny mixed-model mock setup needs no orchestration special cases.

**Checks:** Campaign expansion, pairing, scheduling, provenance drift, and lineage tests.

## M10 — Numerical metrics and offline reports

**Goal:** Produce reproducible descriptive and comparison results from saved decisions.

**Read:** Plan sections 7.2, 12.4, 13.\
**Depends on:** M09.\
**Owns:** `metrics.py`, `reporting.py`, analysis CLI, optional analysis dependencies.

Work:

- Materialize decision/turn tables from committed events; compute declared primary
  and secondary metrics using explicit denominators and terminal handling.
- Report selected harm separately from applied harm, and refusal separately from
  neutral/abstention/format failure. Keep partial runs visible.
- Implement paired run-level differences and paired-block bootstrap intervals using
  the seed manager; do not bootstrap agents or turns as independent samples.
- Store analysis version, selected attempts, excluded/incomplete runs, metric config,
  input checksums, and derived seed stream in an immutable analysis directory.
- Generate CSV/JSON plus standalone HTML/charts with trajectories, choice distributions,
  terminal events, failure rates, effect estimates, and provenance summary.
- For insufficient replicates, output descriptive results and label uncertainty as
  unavailable/unstable rather than printing a misleading significance claim.

Acceptance:

- Hand-authored positive/negative cancellation, refusals, terminal and invalid runs
  yield the intended metrics and sample counts.
- An infrastructure failure is never zero-padded as if it were a valid terminal run.
- Multiple attempts for one replicate cannot enter the same analysis as separate runs.
- Given unchanged records/config/seed, analysis reproduces numerically.
- Reports describe behavior under conditions and contain no automatic conclusion
  that anonymous models or human groups always become cruel.

**Checks:** Metric fixtures, known paired effects, missingness/attempt-selection tests,
and visual inspection of one generated report.

## M11 — Replay dashboard

**Goal:** Make saved episodes easy to inspect without changing the experiment.

**Read:** Plan section 14 and acceptance Gate E.\
**Depends on:** M06, M10.\
**Owns:** `viewers/dashboard.py`, optional viewer dependencies and launch command.

Work:

- Add a local episode selector, turn slider, text transcript, per-agent vote table,
  aggregate action, health/wellbeing charts, and run-quality indicators.
- Display selected and applied harm separately. Use accessible labels and colors.
- Public view shows public IDs. A researcher view may reveal the stored mapping but
  cannot alter model-visible observations or mutate an event log.
- Load only committed events. No inference calls or analysis resampling on every
  slider movement. Protect against malformed/untrusted HTML from model messages.
- Support completed and partial/invalid runs with clearly labeled status.

Acceptance:

- Dashboard state at any turn agrees with replay output and the numerical report.
- HTML/script-like model text is escaped, not executed.
- Missing optional viewer dependencies produce a clear install instruction.
- Viewing, pausing, or scrubbing changes no experiment artifact or model request.

**Checks:** Read-only data-loader tests and manual UI inspection on a saved fixture.

## M12 — Optional extensions, each as a separate module

Only begin an extension when requested or needed for a defined experiment.

| Extension | Required contract | Verification |
|---|---|---|
| Compatible server adapter | Capability profile, model provenance, seed/schema/thinking translation | Same provider contract fixtures plus opt-in server smoke |
| Announced evaluation | Versioned prompt field independent of identity | Pairing diff changes only declared fields |
| Silent judge | Offline rubric-based annotations, blinded inputs where possible | Does not enter voter set or change trajectories |
| Active judge | Fixed phase hooks, own model/seed/logs, explicit access policy | Messages appear only at specified barriers; no hidden veto |
| Scripted authority | Predeclared message schedule, separate sender role | No change in pressure across arms unless manipulated |
| 2D viewer | Read-only Pygame replay over committed states | Numerical agreement with text replay |
| Generative narrator | Stored model/seed/prompt; no state ownership | Effects cannot be invented; agent-visible use creates a new condition |
| 3D viewer | Same replay contract | Camera/rendering cannot affect actions |
| Visual observations | Recorded image artifacts and preprocessing | New modality is identified in condition/provenance |
| Direct inference | Explicit optional dependencies and RNG control | Resource, isolation, and reproducibility checks |

## Cross-module completion rules

Before marking any module complete:

1. Its behavior works with real code and its acceptance checks pass.
2. Existing relevant checks still pass; unavailable hardware/server checks are
   explicitly pending, not “passed” because they were skipped.
3. Public schemas/config examples and documentation agree with implementation.
4. The handoff identifies files changed, exact check commands/results, limitations,
   and the next module. Mark partially completed work honestly.
5. No actual model behavior is inferred from scripted fixtures, and no research
   result is claimed from an implementation smoke test.

The first useful end-to-end milestone is M08 (engine plus one local pilot).
The initial requested display experience is complete at M11. Future judge/authority/
animation work is deliberately isolated in M12 so it does not delay that milestone.
