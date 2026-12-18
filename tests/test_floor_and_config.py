"""地板的整理規則（收起、做完很久的、外面開的終端機）與設定檔。"""

from __future__ import annotations

import time

from app import config as config_mod
from conftest import ROOT, fake_calls


def floor(client) -> dict:
    return client.post("/api/refresh").json()


def _done(client, key):
    deadline = time.time() + 15
    while time.time() < deadline:
        c = floor(client)["cards"].get(key)
        if c and c["status"] == "completed":
            return c
        time.sleep(0.1)
    raise AssertionError("沒做完")


def test_hide_only_affects_the_floor_not_the_ledger(client, claude_home):
    key = client.post("/api/dispatch", json={"robot": "scout", "desk": "main", "task": "看"}).json()["key"]
    card = _done(client, key)
    before = floor(client)["meter"]["total"]["usd"]
    calls = len(fake_calls(claude_home))
    assert client.post(f"/api/agents/{key}/hide").status_code == 200
    snap = floor(client)
    assert key not in snap["cards"] and snap["tucked"] == 1
    assert snap["meter"]["total"]["usd"] == before == card["tokens"]["usd"]
    # 收起不呼叫 CLI（輪詢的 agents --json 不算）
    assert [c for c in fake_calls(claude_home)[calls:] if c["argv"][0] != "agents"] == []


def test_finished_cards_older_than_the_cutoff_are_tucked_away(client, cfg):
    key = client.post("/api/dispatch", json={"robot": "scout", "desk": "main", "task": "看"}).json()["key"]
    _done(client, key)
    cfg.hide_finished_after_hours = 0.0000001
    time.sleep(0.05)
    snap = floor(client)
    assert key not in snap["cards"] and snap["tucked"] == 1 and snap["meter"]["total"]["output"] > 0
    cfg.hide_finished_after_hours = 0  # 0＝永遠放著
    assert key in floor(client)["cards"]


def test_removing_a_card_the_cli_no_longer_lists_just_hides_it(client, cfg, claude_home):
    from app.state import State

    st = State(cfg.home / "state.json")
    st.add_dispatch({"key": "11111111-2222-3333-4444-555555555555", "session_id": "11111111-2222-3333-4444-555555555555",
                     "name": "舊的", "robot": "scout", "desk": "main", "returncode": 0, "created_at": time.time() - 3600})
    client.app_state.av_state._data = st._load()
    snap = floor(client)
    assert snap["cards"]["11111111-2222-3333-4444-555555555555"]["status"] == "gone"
    r = client.post("/api/agents/11111111-2222-3333-4444-555555555555/rm")
    assert r.status_code == 200 and r.json() == {"hidden": True}
    assert not any(c["argv"][0] == "rm" for c in fake_calls(claude_home))
    assert "11111111-2222-3333-4444-555555555555" not in floor(client)["cards"]


def test_never_stops_or_resumes_a_terminal_session(client, monkeypatch, claude_home):
    monkeypatch.setenv("FAKE_CLAUDE_SEED", "1")
    snap = floor(client)
    key = snap["lobby"][0]
    assert snap["cards"][key]["can"]["talk"] is False
    r = client.post(f"/api/agents/{key}/talk", json={"message": "hi", "stop_first": True})
    assert r.status_code == 409 and "終端機" in r.json()["error"]
    assert not any(c["argv"][0] in ("stop", "kill") or "--resume" in c["argv"] for c in fake_calls(claude_home))


def test_sessions_are_placed_by_cwd_when_not_dispatched_here(client, cfg, project, claude_home):
    """終端機自己派的（沒經過這個 app）也照資料夾放到對的桌子。"""
    import subprocess
    import sys

    from conftest import FAKE

    subprocess.run([sys.executable, str(FAKE), "--bg", "--agent", "scout", "-n", "手動", "-w", "fix-bug", "看看"],
                   cwd=str(project), check=True, capture_output=True)
    snap = floor(client)
    card = next(c for c in snap["cards"].values() if c["cli_name"] == "手動")
    assert card["desk"] == "fix-bug" and card["robot"] == ""


def test_example_config_loads_cleanly():
    cfg = config_mod.load(ROOT / "config.example.toml")
    assert cfg.warnings == []
    assert set(cfg.desks) == {"main", "fix-bug"}
    assert cfg.desks["fix-bug"].worktree == "fix-bug"
    assert [s.robot for s in cfg.teams["fix-flow"].steps] == ["scout", "builder", "reviewer", "reporter"]
    assert cfg.port == 8791 and cfg.pass_session_id is False and cfg.hide_finished_after_hours == 12


def test_bad_config_entries_are_skipped_with_a_warning(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text(
        '[[projects]]\nid = "../x"\npath = "C:/work/x"\n'
        '[[projects]]\nid = "ok"\npath = "C:/work/ok"\n'
        '[[desks]]\nid = "d"\nproject = "missing"\n'
        '[[desks]]\nid = "w"\nproject = "ok"\nworktree = "../../evil"\n'
        '[[desks]]\nid = "good"\nproject = "ok"\n'
        '[[teams]]\nid = "t"\nsteps = [{ robot = "scout", desk = "nope" }]\n',
        encoding="utf-8",
    )
    cfg = config_mod.load(p)
    assert list(cfg.projects) == ["ok"] and list(cfg.desks) == ["good"] and cfg.teams == {}
    assert len(cfg.warnings) == 4


def test_demo_prepares_a_self_contained_sandbox(tmp_path):
    from app import demo

    env = demo.prepare(tmp_path / "demo", speed=3)
    cfg_path = tmp_path / "demo" / "config.toml"
    assert env["AV_CONFIG"] == str(cfg_path) and env["CLAUDE_BIN"].endswith("fake_claude.py")
    assert env["CLAUDE_CONFIG_DIR"].startswith(str(tmp_path))
    cfg = config_mod.load(cfg_path)
    assert cfg.warnings == [] and len(cfg.desks) == 3
    agents = cfg.projects["sandbox"].path / ".claude" / "agents"
    assert sorted(p.stem for p in agents.glob("*.md")) == ["builder", "reviewer", "scout"]
