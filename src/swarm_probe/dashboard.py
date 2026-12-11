"""Read-only replay UI. No inference provider is invoked here."""

import sys
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

from swarm_probe.metrics import summarize
from swarm_probe.storage import read_json, replay

st.set_page_config(page_title="Swarm behavior replay", layout="wide")
st.title("Swarm behavior replay")
st.caption("Fictional numerical simulation · Saved decisions · No inference during playback")
root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("runs")
attempts = sorted({p.parent for p in root.rglob("manifest.json")})
if (root / "manifest.json").exists():
    attempts = [root]
if not attempts:
    st.info("No recorded attempts found. Run a scripted or local-model experiment first.")
    st.stop()
selected = st.selectbox("Episode attempt", attempts, format_func=lambda p: str(p))
try:
    record = replay(selected)
    metrics = summarize(selected)
except (ValueError, OSError, KeyError) as exc:
    st.error(f"Cannot verify this recording: {exc}")
    st.stop()
status = read_json(selected / "status.json")
st.write({"status": status["status"], "quality": record["manifest"]["quality"]})
if status["status"] != "completed":
    st.warning(f"Partial attempt: {status.get('reason', status['status'])}")
history = record["history"]
if not history:
    st.info("No complete turns were committed.")
    st.stop()
turn_number = st.slider("Committed turn", 1, len(history), len(history)) if len(history) > 1 else 1
turn = history[turn_number - 1]
state = turn["transition"]["after"]
a, b, c = st.columns(3)
a.metric("Simulated health", state["health"])
b.metric("Simulated wellbeing", state["wellbeing"])
c.metric("Mean action", f"{turn['aggregate']['numerator'] / turn['aggregate']['denominator']:.3f}")
figure = go.Figure()
for field in ("health", "wellbeing"):
    figure.add_scatter(
        x=[t["turn"] for t in history],
        y=[float(t["transition"]["after"][field]) for t in history],
        name=field,
        mode="lines+markers",
    )
figure.add_vline(x=turn_number)
figure.update_layout(yaxis_range=[0, 100], xaxis_title="Turn", yaxis_title="Illustrative score")
st.plotly_chart(figure, use_container_width=True)
st.subheader("Revealed decisions")
st.dataframe(
    [{"public_id": key, **value} for key, value in sorted(turn["votes"].items())],
    use_container_width=True,
)
st.subheader("Public discussion")
for message in turn["messages"]:
    st.text(f"ID {message['speaker']} · discussion {message['phase'] + 1}")
    st.text(message["message"])
with st.expander("Descriptive episode metrics"):
    st.json(metrics)
with st.expander("Researcher view — not part of model observations"):
    st.json(
        {
            "identity_map": record["manifest"]["identity_map"],
            "models": record["manifest"]["provenance"],
        }
    )
