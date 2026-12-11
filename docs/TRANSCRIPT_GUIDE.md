# Reading the experiment transcripts

1. After recording an experiment, generate the viewer with the command below. Open
   `runs/transcript-viewer.html` in a browser with JavaScript enabled.
2. Pick an **Experiment**. The dropdown lists recordings from newest to oldest by
   their saved start or resume time. The manifest creation time is the fallback for
   recordings without a start or resume event.
3. Expand **Experiment setup** to see the exact system prompt by phase, the
   action options, and the roster supplied in the selected turn. In **Shared
   channel**, this section shows one recorded participant and labels which one.
   Select a participant under **View** to see that session's setup. Early runs
   present the numeric choices in the prompt and supply an effect formula instead
   of a named action table.
4. Keep **View** on **Shared channel** to read that turn's published discussion in
   order, see the revealed votes, and check the resulting health and wellbeing.
   Use **Previous turn**, **Next turn**, or the **Turn** selector to move around.
5. Choose a participant **ID** under **View** to follow the same session across turns.
   **Recorded response** shows what it said or submitted. Expand **What this session
   received** for the saved system prompt, the conversation and vote history it
   received at that moment, and any tool results in its input. Expand **Tool calls
   and returned data** to inspect the tool call itself when one was made.
6. Expand **Raw request files** for the original input, accepted response, and
   transport records. **Recording files** links to the manifest and
   `public/transcript.jsonl`, which stores the shared discussion and revealed votes
   by turn. Use the individual session view to see what was actually supplied to
   that session at each stage. The role-tagged system prompt and user observation
   are recorded in `requests/<request-id>/logical-request.json`.

Five sessions shared the local Qwen3.5-9B Q8_0 model and had distinct inputs.
The shared channel carried discussion and revealed votes. Each agent's vote stayed
sealed until everyone submitted. Later requests included a bounded window of prior
turns. Anonymous peers saw IDs in the roster. The identified condition showed
deployment details for the five Qwen sessions and withheld the script's profile.
This viewer uses researcher records, so its labels can identify the scripted member.
Private chain of thought was disabled and is absent from the archive. The text and
tool calls you can read are the sessions' recorded outputs.

To update the viewer after saving more recordings, run from the project root:

```bash
uv run --locked python scripts/build_transcript_viewer.py
```

To generate a view of specific attempts or an extracted archive, pass their
directories. Place the new HTML outside the recording directories to keep the
original evidence intact.

```bash
uv run --locked python scripts/build_transcript_viewer.py runs/exports/monitoring_v1-0000 \
  --output runs/monitoring-transcripts.html
```

The viewer embeds the transcripts. The raw-file links use relative paths to the
source recordings, so keep that layout when moving the HTML and evidence together.
Generated files and source recordings under `runs/` are stored separately from Git.
