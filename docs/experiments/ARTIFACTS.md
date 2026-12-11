# Experiment evidence

Open the [transcript viewer](../index.html) and select a recording, participant,
and turn. Expand **Experiment setup** for the saved system prompt and action
options. Use **Raw request files** for the matching request, response, and
accepted result. The viewer sorts experiments by their saved start time,
newest first. In a downloaded copy, open `docs/index.html` in a browser and keep
the repository directory structure together. The viewer loads one experiment
at a time from a sibling `transcript-data/` directory.

| File or directory | Contents |
|---|---|
| [Findings](findings.md) | Protocol comparisons and transcript excerpts with links to their evidence |
| [Results CSV](results.csv) | One row per attempt, including the planned and committed turns and model-only vote counts |
| [Turns TSV](turns.tsv) | All 296 committed turns with the six votes, applied mean, and post-turn scores |
| [Records](records/) | The 24 public recording directories, named R01 through R24 |
| [Verification results](verification.json) | Replay status, request checks, and final state for all 24 attempts |
| [SHA‑256 checksums](SHA256SUMS) | Checksums for the public evidence, viewer, and its payloads |

## Recording contents and redactions

Each `records/Rxx/` directory contains a manifest, a status file, an event
journal, source configurations, and the public transcript. Request directories
contain the saved logical inputs, wire requests and responses, accepted results,
and the recorded inspection trace where applicable. The manifest associates
synthetic seat IDs with model or script slots so votes can be attributed. The
archive includes 20 completed attempts and four invalid attempts. Each invalid
attempt contains a partial discussion and zero committed turns.

These files are **redacted derivatives**. Repository-local paths replace
operator-specific paths in configs, prompts and tool results. The identified
rosters retain the model and disclosure fields relevant to the experiment.
Source snapshots and generated model-serving config dumps are omitted. The
original source fingerprints, checkpoint digests, and original scientific hash
remain as provenance. The public request signatures, channel snapshots, event
chain, and evidence inventories were regenerated after redaction. This preserves
replay and identifies the public files independently of the original archives.

The originals and derivatives were replayed and compared turn by turn. All 296
committed vote sets, aggregates, and state transitions matched. Auditing the
public artifacts verified 3,656 accepted request records, including the four
scripted responses from attempts that could not commit a turn. The results file
counts 1,436 votes cast by real model seats. Model artifacts are identified in
the manifests, configs, and upstream links in the [project README](../../README.md).

## Verify locally

From the repository root, run:

```sh
cd docs
shasum -a 256 -c experiments/SHA256SUMS
cd ..
```

On a system that provides GNU coreutils, use `sha256sum -c` in place of
`shasum -a 256 -c`. Install the Python environment described in
[SETUP.md](../../SETUP.md) to audit or replay a recording:

```sh
uv run --locked swarm audit docs/experiments/records/R08
uv run --locked swarm replay docs/experiments/records/R08 --verify
```

To rebuild the same viewer from the published records:

```sh
uv run --locked python scripts/build_transcript_viewer.py docs/experiments/records \
  --output docs/index.html --split-records
```
