"""用假的 claude 從頭走一遍：派工 → 出現在地板上 → 對話讀得到 → 說話 → 改名 → 交棒 → 停 → 移除。"""

from __future__ import annotations

import time

from conftest import fake_calls

FORBIDDEN = ("--dangerously-skip-permissions", "--allow-dangerously-skip-permissions", "bypassPermissions", "dontAsk")


def floor(client) -> dict:
    return client.post("/api/refresh").json()


def wait_status(client, key, statuses, timeout=15.0) -> dict:
    deadline = time.time() + timeout
    card = None
    while time.time() < deadline:
        card = floor(client)["cards"].get(key)
        if card and card["status"] in statuses:
            return card
        time.sleep(0.1)
    raise AssertionError(f"{key} 停在 {card and card['status']}，等不到 {statuses}")


def test_preview_changes_nothing(client, claude_home, cfg):
    r = client.post("/api/preview", json={"robot": "scout", "desk": "fix-bug", "task": "看一下"}).json()
    assert r["ok"] is True
    assert r["argv"][-1] == "看一下" and "-w" in r["argv"] and "fix-bug" in r["argv"]
    assert fake_calls(claude_home) == []
    assert not (cfg.home / "state.json").exists()


def test_full_round_trip(client, claude_home, project):
    # 派工（團隊第 1 棒）
    r = client.post("/api/dispatch", json={
        "robot": "scout", "desk": "main", "name": "偵察-bug", "team": "fix-flow", "step": 0,
        "task": "跑 python -m unittest 會失敗的那兩支，各是哪一行造成的？",
    })
    assert r.status_code == 200, r.text
    key = r.json()["key"]

    # 出現在主桌上，做完
    card = wait_status(client, key, ("completed",))
    snap = floor(client)
    assert key in next(d for d in snap["desks"] if d["id"] == "main")["cards"]
    assert card["robot"] == "scout" and card["name"] == "偵察-bug"
    assert card["team"]["next"] == {"robot": "builder", "desk": "fix-bug"}
    assert card["tokens"]["output"] > 0 and card["tokens"]["usd"] > 0
    assert card["models"] == ["claude-haiku-5-5"]  # 從 scout.md 的 model: haiku
    assert len(card["subagents"]) == 1
    assert snap["meter"]["robots"][0]["robot"] == "scout"

    # 對話讀得到：使用者的任務、工具呼叫（含結果）、最後的回報、子 agent
    conv = client.get(f"/api/agents/{key}/conversation").json()
    kinds = [i["kind"] for i in conv["items"]]
    assert kinds[0] == "user" and "tool" in kinds and kinds[-1] == "assistant"
    tools = [i for i in conv["items"] if i["kind"] == "tool"]
    assert all(t["result"] is not None for t in tools)
    agent_tool = next(t for t in tools if t["name"] == "Agent")
    assert agent_tool["subagent"] == conv["subagents"][0]["id"]
    sub = client.get(f"/api/agents/{key}/conversation?subagent={agent_tool['subagent']}").json()
    assert any(i["kind"] == "assistant" for i in sub["items"])

    # 改名（只改這個 app 的別名）
    assert client.post(f"/api/agents/{key}/rename", json={"name": "偵察-找bug"}).status_code == 200
    card = floor(client)["cards"][key]
    assert card["name"] == "偵察-找bug" and card["cli_name"] == "偵察-bug" and card["aliased"]

    # 交棒：草稿帶原本的任務＋回報，提議團隊的下一棒；不會自己開工
    before = len(fake_calls(claude_home))
    draft = client.post(f"/api/agents/{key}/handoff", json={}).json()
    assert len(fake_calls(claude_home)) == before
    assert (draft["robot"], draft["desk"], draft["team"], draft["step"], draft["parent"]) == ("builder", "fix-bug", "fix-flow", 1, key)
    assert "跑 python -m unittest" in draft["task"] and "calc.py:8" in draft["task"]

    r = client.post("/api/dispatch", json=draft)
    assert r.status_code == 200, r.text
    key2 = r.json()["key"]
    card2 = wait_status(client, key2, ("completed",))
    assert card2["desk"] == "fix-bug" and card2["parent"] == key
    assert card2["cwd"].replace("\\", "/").endswith(".claude/worktrees/fix-bug")

    # 第三棒的「原本的任務」還是第一棒的任務，不是第二棒的交棒文字
    draft3 = client.post(f"/api/agents/{key2}/handoff", json={}).json()
    assert draft3["robot"] == "reviewer"
    original = draft3["task"].split("## 原本的任務\n", 1)[1].split("\n\n## ", 1)[0]
    assert original == "跑 python -m unittest 會失敗的那兩支，各是哪一行造成的？"

    # 接著說話（做完的 session：直接 --resume）
    r = client.post(f"/api/agents/{key}/talk", json={"message": "也看一下 README"})
    assert r.status_code == 200, r.text
    wait_status(client, key, ("completed",))
    conv = client.get(f"/api/agents/{key}/conversation").json()
    assert any(i["kind"] == "user" and i["text"] == "也看一下 README" for i in conv["items"])

    # 移除（claude rm）→ 從畫面消失
    assert client.post(f"/api/agents/{key}/rm").status_code == 200
    assert key not in floor(client)["cards"]

    # 從頭到尾，送出去的 argv 沒有任何跳過權限的東西
    for call in fake_calls(claude_home):
        assert not set(call["argv"]) & set(FORBIDDEN)


def test_talking_to_a_running_session_needs_stop_first(client, claude_home, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_SPEED", "0.01")  # 慢到一直在跑
    key = client.post("/api/dispatch", json={"robot": "builder", "desk": "fix-bug", "task": "修好"}).json()["key"]
    wait_status(client, key, ("working", "needs_input"))
    r = client.post(f"/api/agents/{key}/talk", json={"message": "先停"})
    assert r.status_code == 409 and "複本" in r.json()["error"]
    r = client.post(f"/api/agents/{key}/talk", json={"message": "改用另一個做法", "stop_first": True})
    assert r.status_code == 200, r.text
    argvs = [c["argv"] for c in fake_calls(claude_home)]
    i_stop = next(i for i, a in enumerate(argvs) if a[0] == "stop")
    i_resume = next(i for i, a in enumerate(argvs) if "--resume" in a)
    assert i_stop < i_resume
    # 沒有開出複本：清單上還是只有這一隻
    assert len([c for c in floor(client)["cards"].values() if c["robot"]]) == 1


def test_stop(client, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_SPEED", "0.01")
    key = client.post("/api/dispatch", json={"robot": "scout", "desk": "main", "task": "慢慢看"}).json()["key"]
    card = wait_status(client, key, ("working",))
    assert card["can"]["stop"] is True
    assert client.post(f"/api/agents/{key}/stop").status_code == 200
    card = wait_status(client, key, ("stopped",))
    assert card["can"]["stop"] is False and card["can"]["talk"] is True


def test_failed_run_shows_as_failed(client):
    key = client.post("/api/dispatch", json={"robot": "reviewer", "desk": "main", "task": "審查 [fail]"}).json()["key"]
    card = wait_status(client, key, ("failed",))
    assert "API Error" in card["line"]["text"]


def test_dispatch_failure_from_cli_is_reported_and_recorded(client, cfg, tmp_path):
    failing = tmp_path / "failing_claude.py"
    failing.write_text(
        "import sys\n"
        "if sys.argv[1:3] == ['agents', '--json']:\n    print('[]'); sys.exit(0)\n"
        "sys.stderr.write('error: not logged in\\n'); sys.exit(1)\n",
        encoding="utf-8",
    )
    cfg.claude_bin = str(failing)
    r = client.post("/api/dispatch", json={"robot": "scout", "desk": "main", "task": "看"})
    assert r.status_code == 502 and "not logged in" in r.json()["error"]
    key = r.json()["key"]
    card = floor(client)["cards"][key]
    assert card["status"] == "failed" and card["robot"] == "scout"


def test_unknown_robot_is_refused(client):
    r = client.post("/api/dispatch", json={"robot": "nobody", "desk": "main", "task": "a"})
    assert r.status_code == 400 and "找不到機器人" in r.json()["error"]


def test_sessions_started_elsewhere_show_in_the_lobby(client, monkeypatch, claude_home):
    monkeypatch.setenv("FAKE_CLAUDE_SEED", "1")
    snap = floor(client)
    assert len(snap["lobby"]) == 1
    card = snap["cards"][snap["lobby"][0]]
    assert card["kind"] == "interactive" and card["robot"] == "" and card["can"]["stop"] is False


def test_logs(client):
    key = client.post("/api/dispatch", json={"robot": "scout", "desk": "main", "task": "看"}).json()["key"]
    wait_status(client, key, ("completed",))
    r = client.get(f"/api/agents/{key}/logs").json()
    assert r["ok"] and "calc.py" in r["text"]


def test_missing_claude_is_shown_not_crashing(client, cfg):
    cfg.claude_bin = "definitely-not-a-real-claude-binary-xyz"
    snap = floor(client)
    assert snap["cli"]["ok"] is False and "找不到" in snap["cli"]["error"]
    r = client.post("/api/preview", json={"robot": "scout", "desk": "main", "task": "t"}).json()
    assert r["ok"] is False and any("找不到 claude" in p for p in r["problems"])


def test_poller_thread_serves_cached_snapshots(cfg):
    from fastapi.testclient import TestClient

    from app.server import create_app
    from conftest import BASE_URL, TOKEN

    app = create_app(cfg, token=TOKEN, start_poller=True)
    with TestClient(app, base_url=BASE_URL) as c:
        c.headers.update({"X-AV-Token": TOKEN})
        deadline = time.time() + 10
        snap = {}
        while time.time() < deadline:
            snap = c.get("/api/floor").json()
            if snap.get("rev"):
                break
            time.sleep(0.1)
        assert snap["cli"]["ok"] is True
        again = c.get(f"/api/floor?rev={snap['rev']}").json()
        assert again == {"rev": snap["rev"], "unchanged": True}


import pytest  # noqa: E402

from app import floor as floor_mod  # noqa: E402


@pytest.mark.parametrize("env, pass_sid", [
    ({}, False),                                                        # 印出短 id、清單上也有短 id
    ({"FAKE_CLAUDE_HIDE_SHORT_ID": "1"}, False),                        # 清單上沒有短 id → 用 session id 的開頭認
    ({"FAKE_CLAUDE_HIDE_SHORT_ID": "1", "FAKE_CLAUDE_QUIET": "1"}, False),  # 什麼都沒印 → 只能靠名字＋時間＋資料夾
    ({}, True),                                                         # 帶了 --session-id 也會被忽略
])
def test_dispatched_sessions_are_recognised_however_the_cli_reports_them(client, cfg, monkeypatch, env, pass_sid):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    cfg.pass_session_id = pass_sid
    key = client.post("/api/dispatch", json={"robot": "scout", "desk": "fix-bug", "name": "認得我嗎", "task": "看"}).json()["key"]
    card = wait_status(client, key, ("completed",))
    assert card["robot"] == "scout" and card["desk"] == "fix-bug" and card["session_id"]
    # 只有一張卡：沒有一張「外面開的」重複出現
    assert [c["cli_name"] for c in floor(client)["cards"].values()] == ["認得我嗎"]
    # 認出來之後就能讀對話
    assert client.get(f"/api/agents/{key}/conversation").json()["items"]


def test_a_name_used_today_must_be_changed(client):
    assert client.post("/api/dispatch", json={"robot": "scout", "desk": "main", "name": "偵察", "task": "a"}).status_code == 200
    r = client.post("/api/preview", json={"robot": "scout", "desk": "main", "name": "偵察", "task": "b"}).json()
    assert r["ok"] is False and any("名字" in p for p in r["problems"])
    # 不填名字就自動編號，不會撞
    r = client.post("/api/preview", json={"robot": "scout", "desk": "main", "task": "b"}).json()
    assert r["ok"] is True and r["name"] == "scout-2"


@pytest.mark.parametrize("stdout, want", [
    ("Started background session 1a2b3c4d (x)\n  claude attach 1a2b3c4d", {"short_id": "1a2b3c4d"}),
    ("bg-7f3a\n", {"short_id": "bg-7f3a"}),
    ("session 11111111-2222-3333-4444-555555555555 started", {"session_id": "11111111-2222-3333-4444-555555555555"}),
    ("", {}),
    ("某些我們看不懂的句子。\n", {}),
])
def test_ids_are_picked_out_of_bg_output(stdout, want):
    assert floor_mod.ids_from_bg_output(stdout) == want


def test_default_names_skip_names_typed_by_hand(client):
    assert client.post("/api/dispatch", json={"robot": "builder", "desk": "main", "name": "scout-1", "task": "a"}).status_code == 200
    r = client.post("/api/preview", json={"robot": "scout", "desk": "main", "task": "b"}).json()
    assert r["ok"] is True and r["name"] == "scout-2"
