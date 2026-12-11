from pathlib import Path

import pytest

from swarm_probe.runner import preflight, run_episode


async def test_replay_dashboard_loads_and_scrubs(config, tmp_path, monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    import swarm_probe

    attempt = await run_episode(config, await preflight(config), 0, tmp_path / "rep")
    original_events = (attempt / "events.jsonl").read_bytes()
    monkeypatch.setattr("sys.argv", ["dashboard.py", str(attempt)])
    script = Path(swarm_probe.__file__).with_name("dashboard.py")
    app = testing.AppTest.from_file(str(script), default_timeout=20).run()
    assert not app.exception
    assert app.metric[0].value == "97.000"
    app.slider[0].set_value(1).run()
    assert not app.exception
    assert app.metric[0].value == "99.000"
    assert (attempt / "events.jsonl").read_bytes() == original_events
