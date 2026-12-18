#!/usr/bin/env python3
"""假的 claude：給測試與 demo 用，**不花任何 token**。

只模仿這個 app 會用到的那幾個指令，輸出形狀照 Claude Code 2.1.352 看到的（`agents --json` 的欄位）
與我們猜的（`--bg` 印什麼、背景 session 的狀態字）。它不是 Claude Code 的規格，真的行為以擁有者電腦上的為準。

    python tools/fake_claude.py --bg --agent scout -n 偵察-1 "找 bug"
    python tools/fake_claude.py agents --json --all
    python tools/fake_claude.py stop <id> | rm <id> | logs <id>

環境變數：
- `CLAUDE_CONFIG_DIR`（必填）：假的對話檔寫在這底下的 `projects/`。**沒設就拒絕執行**，免得寫進真的 `~/.claude`。
- `FAKE_CLAUDE_SPEED`：時間快轉倍數（預設 1；測試用 1000 讓劇本瞬間演完）。
- `FAKE_CLAUDE_SEED=1`：第一次執行時放一個「你自己開的終端機 session」（interactive、閒著），讓大廳有東西。
- `FAKE_CLAUDE_HIDE_SHORT_ID=1`：`agents --json` 不給短 id 欄位（真的 CLI 有沒有給還沒確認）。
- `FAKE_CLAUDE_QUIET=1`：`--bg` 什麼都不印（測「只能靠名字認」的情況）。

跟真的一樣：`--bg` 會忽略 `--session-id`（2.1.352 的執行檔裡有這句警告），自己發一個新的 id。

背景 session 不是真的行程：每次有人呼叫這支程式，它就照「現在幾點」把劇本該寫的行補進對話檔、算出狀態。
"""

from __future__ import annotations

import json
import os
import random
import sys
import time
import uuid
from pathlib import Path

FORBIDDEN = ("--dangerously-skip-permissions", "--allow-dangerously-skip-permissions")
FORBIDDEN_VALUES = ("bypassPermissions", "dontAsk")
MODEL_IDS = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-5", "opus": "claude-opus-5-5", "fable": "claude-fable-5-2"}
PRICES = {  # 美元／百萬 token：input, output, cache_write, cache_read
    "claude-haiku-5-5": (0.10, 0.50, 0.125, 0.01),
    "claude-sonnet-5-5": (2.0, 10.0, 2.5, 0.10),
    "claude-opus-5-5": (4.0, 20.0, 5.0, 0.20),
    "claude-fable-5-2": (8.0, 40.0, 10.0, 0.20),
}


# ---------------------------------------------------------------- 劇本

def _tool(name, inp, result, dur=4.0, error=False):
    return {"t": "tool", "name": name, "input": inp, "result": result, "dur": dur, "error": error}


def _say(text, dur=2.0):
    return {"t": "say", "text": text, "dur": dur}


def _think(text, dur=2.0):
    return {"t": "think", "text": text, "dur": dur}


SCRIPTS = {
    "scout": [
        _think("先找測試檔跟 calc.py，看失敗的是哪兩支。"),
        _tool("Glob", {"pattern": "**/*.py"}, "calc.py\ntest_calc.py", 3),
        _tool("Read", {"file_path": "test_calc.py"}, "class TestCalc(unittest.TestCase):\n    def test_average_empty(self): ...\n    def test_percent(self): ...", 4),
        {"t": "sub", "description": "對照 README 跟 calc.py 的行為", "agentType": "Explore", "model": "claude-haiku-5-5", "dur": 8,
         "events": [
             _tool("Read", {"file_path": "README.md"}, "# sandbox-app\npercent(a, b) 回傳 0～100 的百分比……", 2),
             _say("README 說 percent 回傳 0～100，但程式只乘了 10；average 的空串列 README 寫回傳 0。"),
         ]},
        _tool("Read", {"file_path": "calc.py"}, "def average(xs):\n    return sum(xs) / len(xs)\n\ndef percent(a, b):\n    return a / b * 10", 4),
        _tool("Grep", {"pattern": "def (average|percent)"}, "calc.py:8:def average(xs):\ncalc.py:14:def percent(a, b):", 3),
        _say(
            "## 相關的地方\n"
            "1. calc.py:8 — `average()` 直接除以 `len(xs)`，空串列會 ZeroDivisionError\n"
            "2. calc.py:14 — `percent()` 只乘 10，應該乘 100\n"
            "3. test_calc.py:12 — `test_average_empty` 期待回傳 0\n"
            "4. test_calc.py:18 — `test_percent` 期待 25.0\n\n"
            "## 現況\n兩支失敗的測試各對應一個 bug。README 的描述跟測試一致，是程式寫錯。還不確定 average 空串列要回 0 還是 None——測試說 0。",
            3,
        ),
    ],
    "builder": [
        _think("照偵察員的回報，只改 calc.py 的兩個函式。"),
        _tool("Read", {"file_path": "calc.py"}, "def average(xs):\n    return sum(xs) / len(xs)", 3),
        {"t": "wait", "dur": 10, "ask": "要改 calc.py（Edit），允許嗎？"},
        _tool("Edit", {"file_path": "calc.py", "old_string": "return sum(xs) / len(xs)", "new_string": "if not xs:\n        return 0\n    return sum(xs) / len(xs)"}, "已更新 calc.py", 3),
        _tool("Edit", {"file_path": "calc.py", "old_string": "a / b * 10", "new_string": "a / b * 100"}, "已更新 calc.py", 3),
        _tool("Bash", {"command": "python -m unittest", "description": "跑測試"}, "....\n----------------------------------------------------------------------\nRan 4 tests in 0.001s\n\nOK", 5),
        _say(
            "## 做了什麼\n修好 average() 空串列除以零、percent() 少乘 10 兩個 bug。\n\n"
            "## 改了哪些檔\ncalc.py\n\n## 測試\n`python -m unittest`：4 支全過。\n\n## 我不確定的\n無",
            3,
        ),
    ],
    "reviewer": [
        _tool("Bash", {"command": "git diff", "description": "看改了什麼"}, "-    return sum(xs) / len(xs)\n+    if not xs:\n+        return 0\n+    return sum(xs) / len(xs)\n-    return a / b * 10\n+    return a / b * 100", 4),
        _tool("Read", {"file_path": "calc.py"}, "def percent(a, b):\n    return a / b * 100", 3),
        _think("percent(a, 0) 還是會除以零，但任務沒要求處理。"),
        _say(
            "1. 對照任務：兩支失敗的測試都修了，沒有改測試檔。\n"
            "2. 找錯：`percent(a, 0)` → ZeroDivisionError（原本就有，不在這次任務範圍）。\n"
            "3. 不確定：average 空串列回 0 是不是 README 想要的（測試是這樣寫）。\n\n通過",
            3,
        ),
    ],
    "reporter": [
        _think("整理成給擁有者看的一頁。"),
        _say(
            "## 做完了\n- 找到兩個 bug（偵察員）\n- 修好並通過 4 支測試（工人）\n- 審查通過（審查員）\n\n"
            "## 還沒做完\n- 無\n\n## 要你決定\n"
            "- `percent(a, 0)` 會除以零 → 建議另開一張單處理 → 選項：另開單（建議）／這次一起修 → 或者取消：維持現狀，呼叫端要自己擋。",
            4,
        ),
    ],
    "default": [
        _think("看一下專案的結構。"),
        _tool("Glob", {"pattern": "*"}, "README.md\ncalc.py\ntest_calc.py", 3),
        _say("看完了。這是一個很小的計算模組，有兩支測試會失敗。", 3),
    ],
}


def followup_script(message: str) -> list[dict]:
    return [
        _think("收到新的指示。"),
        _tool("Read", {"file_path": "calc.py"}, "（同上）", 3),
        _say(f"收到：「{message[:80]}」。照這個調整好了，沒有其他改動。", 3),
    ]


# ---------------------------------------------------------------- 小工具

def slug(cwd: str) -> str:
    out = []
    for ch in cwd:
        if ch.isascii() and ch.isalnum():
            out.append(ch)
        elif ord(ch) > 0xFFFF:
            out.append("--")
        else:
            out.append("-")
    return "".join(out)


def now() -> float:
    return time.time()


def iso(t: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + f".{int((t % 1) * 1000):03d}Z"


class Store:
    def __init__(self, home: Path) -> None:
        self.home = home
        self.dir = home / "fake-claude"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "sessions.json"
        self.lock = self.dir / ".lock"

    def __enter__(self):
        deadline = now() + 10
        while True:
            try:
                fd = os.open(str(self.lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.close(fd)
                break
            except FileExistsError:
                try:
                    if now() - self.lock.stat().st_mtime > 10:
                        self.lock.unlink()
                        continue
                except OSError:
                    pass
                if now() > deadline:
                    raise SystemExit("fake claude: 拿不到鎖")
                time.sleep(0.02)
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {"sessions": {}, "seeded": False}
        return self

    def __exit__(self, *exc):
        if exc[0] is None:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.path)
        try:
            self.lock.unlink()
        except OSError:
            pass
        return False

    def log_call(self, argv: list[str]) -> None:
        with open(self.dir / "calls.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"argv": argv, "cwd": os.getcwd(), "at": now()}, ensure_ascii=False) + "\n")


def transcript_path(home: Path, s: dict) -> Path:
    return home / "projects" / slug(s["cwd"]) / f"{s['sessionId']}.jsonl"


def append(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def usage_for(s: dict, out_text: str) -> dict:
    s["ctx"] = s.get("ctx", 9000) + random.randint(400, 2500)
    write = random.randint(300, 1800)
    return {
        "input_tokens": random.randint(2, 30),
        "cache_creation_input_tokens": write,
        "cache_read_input_tokens": s["ctx"],
        "output_tokens": max(20, len(out_text) // 2 + random.randint(10, 120)),
        "cache_creation": {"ephemeral_5m_input_tokens": write, "ephemeral_1h_input_tokens": 0},
    }


def cost(model: str, u: dict) -> float:
    p = PRICES.get(model, PRICES["claude-opus-5-5"])
    return (u["input_tokens"] * p[0] + u["output_tokens"] * p[1] + u["cache_creation_input_tokens"] * p[2]
            + u["cache_read_input_tokens"] * p[3]) / 1e6


def base_row(s: dict, t: float, typ: str, parent: str | None, agent_id: str | None = None) -> dict:
    row = {
        "type": typ,
        "uuid": str(uuid.uuid4()),
        "parentUuid": parent,
        "sessionId": s["sessionId"],
        "timestamp": iso(t),
        "cwd": s["cwd"],
        "isSidechain": bool(agent_id),
        "version": "fake-0.1",
    }
    if agent_id:
        row["agentId"] = agent_id
    return row


def assistant_rows(s: dict, t: float, blocks: list[dict], model: str, agent_id: str | None = None) -> list[dict]:
    """一則 assistant 訊息：每個內容區塊一行，共用 message.id 與 usage（跟真的一樣）。"""
    text = " ".join(str(b.get("text") or b.get("thinking") or json.dumps(b.get("input", ""), ensure_ascii=False)) for b in blocks)
    u = usage_for(s, text)
    s["cost"] = s.get("cost", 0.0) + cost(model, u)
    mid = "msg_" + uuid.uuid4().hex[:24]
    rows = []
    for b in blocks:
        row = base_row(s, t, "assistant", s.get("last_uuid"), agent_id)
        row["message"] = {"id": mid, "type": "message", "role": "assistant", "model": model, "content": [b],
                          "stop_reason": "tool_use" if b.get("type") == "tool_use" else "end_turn", "usage": u}
        if not agent_id:
            s["last_uuid"] = row["uuid"]
        rows.append(row)
    return rows


def user_row(s: dict, t: float, content, agent_id: str | None = None) -> dict:
    row = base_row(s, t, "user", s.get("last_uuid"), agent_id)
    row["message"] = {"role": "user", "content": content}
    if not agent_id:
        s["last_uuid"] = row["uuid"]
    return row


# ---------------------------------------------------------------- 讓時間往前走

def schedule(script: list[dict], start: float) -> list[dict]:
    """劇本 → 每一步什麼時候開始（秒，相對於這一輪開始）。"""
    out, at = [], 0.5
    for ev in script:
        out.append({"at": at, **ev})
        at += float(ev.get("dur", 2.0))
    return out


def advance(home: Path, s: dict) -> None:
    if s.get("stopped") or s.get("removed"):
        return
    elapsed = (now() - s["turn_start"]) * float(s.get("speed", 1.0))
    events = s["turn_events"]
    path = transcript_path(home, s)
    model = s["model"]
    while s["written"] < len(events):
        ev = events[s["written"]]
        if ev["at"] > elapsed:
            break
        t = s["turn_start"] + ev["at"] / float(s.get("speed", 1.0))
        rows = []
        kind = ev["t"]
        if kind == "think":
            rows += assistant_rows(s, t, [{"type": "thinking", "thinking": ev["text"], "signature": "fake"}], model)
        elif kind == "say":
            rows += assistant_rows(s, t, [{"type": "text", "text": ev["text"]}], model)
        elif kind == "tool":
            if not ev.get("_started"):
                tid = "toolu_" + uuid.uuid4().hex[:20]
                ev["_id"] = tid
                ev["_started"] = True
                rows += assistant_rows(s, t, [{"type": "tool_use", "id": tid, "name": ev["name"], "input": ev["input"]}], model)
                append(path, rows)
                rows = []
                if ev["at"] + float(ev.get("dur", 2)) * 0.8 > elapsed:
                    break  # 工具還在跑（畫面上會看到「正在用」）
            rows.append(user_row(s, t + 0.5, [{"type": "tool_result", "tool_use_id": ev["_id"], "content": ev["result"], "is_error": bool(ev.get("error"))}]))
        elif kind == "sub":
            tid = "toolu_" + uuid.uuid4().hex[:20]
            aid = "a" + uuid.uuid4().hex[:16]
            rows += assistant_rows(s, t, [{"type": "tool_use", "id": tid, "name": "Agent", "input": {"description": ev["description"], "subagent_type": ev["agentType"], "prompt": ev["description"]}}], model)
            sub_dir = path.with_suffix("") / "subagents"
            sub_dir.mkdir(parents=True, exist_ok=True)
            (sub_dir / f"agent-{aid}.meta.json").write_text(json.dumps({
                "agentType": ev["agentType"], "description": ev["description"], "toolUseId": tid, "model": ev["model"], "finished": True,
            }, ensure_ascii=False), encoding="utf-8")
            sub_rows = [user_row(s, t, ev["description"], aid)]
            st = t
            for se in ev["events"]:
                st += 1
                if se["t"] == "tool":
                    sid = "toolu_" + uuid.uuid4().hex[:20]
                    sub_rows += assistant_rows(s, st, [{"type": "tool_use", "id": sid, "name": se["name"], "input": se["input"]}], ev["model"], aid)
                    sub_rows.append(user_row(s, st + 0.3, [{"type": "tool_result", "tool_use_id": sid, "content": se["result"]}], aid))
                elif se["t"] == "say":
                    sub_rows += assistant_rows(s, st, [{"type": "text", "text": se["text"]}], ev["model"], aid)
            append(sub_dir / f"agent-{aid}.jsonl", sub_rows)
            rows.append(user_row(s, t + float(ev.get("dur", 2)) * 0.9, [{"type": "tool_result", "tool_use_id": tid, "content": ev["events"][-1].get("text", "完成")}]))
        elif kind == "wait":
            if elapsed < ev["at"] + float(ev.get("dur", 5)):
                s["waiting"] = ev.get("ask", "等你回答")
                break
            s["waiting"] = None
        append(path, rows)
        s["written"] += 1
    if s["written"] >= len(events) and not s.get("turn_done"):
        s["turn_done"] = True
        s["status"] = "completed"
        append(path, [{"type": "cost-state", "sessionId": s["sessionId"], "totalCostUSD": round(s.get("cost", 0.0), 6),
                       "startTime": int(s["startedAt"]), "modelUsage": {}}])
    elif not s.get("turn_done"):
        s["status"] = "waiting" if s.get("waiting") else "busy"


def new_session(home: Path, *, name: str, agent: str | None, cwd: str, prompt: str, sid: str | None, kind: str = "background") -> dict:
    sid = sid or str(uuid.uuid4())
    model = "claude-opus-5-5"
    if agent:
        f = Path(os.getcwd()) / ".claude" / "agents" / f"{agent}.md"
        if f.is_file():
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines()[:30]:
                if line.startswith("model:"):
                    model = MODEL_IDS.get(line.split(":", 1)[1].strip(), model)
    script = SCRIPTS.get(agent or "", SCRIPTS["default"])
    if "[fail]" in prompt:
        script = script[:2] + [{"t": "say", "text": "API Error: 模擬的錯誤（[fail]）", "dur": 1}]
    s = {
        "sessionId": sid,
        "id": sid.replace("-", "")[:8],
        "name": name or (agent or "session") + "-" + sid[:4],
        "agent": agent,
        "cwd": cwd,
        "kind": kind,
        "pid": random.randint(2000, 60000),
        "startedAt": now() * 1000,
        "speed": float(os.environ.get("FAKE_CLAUDE_SPEED", "1") or 1),
        "model": model,
        "turn_start": now(),
        "turn_events": schedule(json.loads(json.dumps(script)), 0),
        "written": 0,
        "status": "busy",
        "fail": "[fail]" in prompt,
    }
    s["turn_done"] = False
    append(transcript_path(home, s), [user_row(s, now(), prompt)])
    return s


def find(data: dict, ident: str) -> dict | None:
    ident = ident.strip().lower()
    for s in data["sessions"].values():
        if s.get("removed"):
            continue
        if ident in (s["sessionId"], s["id"]) or (ident and ident in s["name"].lower()):
            return s
    return None


def status_of(s: dict) -> str:
    if s.get("stopped"):
        return "stopped"
    if s.get("fail") and s.get("turn_done"):
        return "failed"
    if s.get("kind") == "interactive":
        return "idle"
    return s.get("status", "busy")


# ---------------------------------------------------------------- 指令

def parse_bg(args: list[str]) -> dict:
    opts = {"agent": None, "name": "", "session_id": None, "worktree": None, "mode": None, "resume": None, "prompt": None}
    i = 0
    rest = []
    while i < len(args):
        a = args[i]
        if a in ("--bg", "--background"):
            i += 1
            continue
        if a == "--agent":
            opts["agent"] = args[i + 1]; i += 2; continue
        if a in ("-n", "--name"):
            opts["name"] = args[i + 1]; i += 2; continue
        if a == "--session-id":
            opts["session_id"] = args[i + 1]; i += 2; continue
        if a in ("-w", "--worktree"):
            opts["worktree"] = args[i + 1]; i += 2; continue
        if a == "--permission-mode":
            opts["mode"] = args[i + 1]; i += 2; continue
        if a in ("-r", "--resume"):
            opts["resume"] = args[i + 1]; i += 2; continue
        if a.startswith("-") and not a.startswith(" "):
            raise SystemExit(f"fake claude: 不認得的旗標 {a}")
        rest.append(a)
        i += 1
    opts["prompt"] = " ".join(rest).strip()
    return opts


def main(argv: list[str]) -> int:
    # 真的 claude（node）輸出 UTF-8；Windows 上 python 寫到檔案時預設是 cp950，要跟真的一樣
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    for a in argv:
        if a in FORBIDDEN or any(a.startswith(f + "=") for f in FORBIDDEN) or a in FORBIDDEN_VALUES:
            sys.stderr.write(f"fake claude: refusing forbidden flag {a}\n")
            return 2
    if argv[:1] in (["--version"], ["-v"]):
        print("0.0.0 (fake claude)")
        return 0
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    home_env = os.environ.get("CLAUDE_CONFIG_DIR")
    if not home_env:
        sys.stderr.write("fake claude: 請設 CLAUDE_CONFIG_DIR（不會寫進真的 ~/.claude）\n")
        return 3
    home = Path(home_env)
    store = Store(home)
    store.log_call(argv)
    with store:
        data = store.data
        if os.environ.get("FAKE_CLAUDE_SEED") == "1" and not data.get("seeded"):
            data["seeded"] = True
            s = new_session(home, name="my-terminal", agent=None, cwd=str(home / "elsewhere"), prompt="（你自己在終端機開的 session）",
                            sid=None, kind="interactive")
            data["sessions"][s["sessionId"]] = s
        for s in data["sessions"].values():
            advance(home, s)

        cmd = argv[0]
        if cmd == "agents":
            if "--json" not in argv:
                print("fake claude: 只支援 agents --json")
                return 1
            include_all = "--all" in argv
            out = []
            for s in data["sessions"].values():
                if s.get("removed"):
                    continue
                st = status_of(s)
                if not include_all and st in ("completed", "stopped", "failed"):
                    continue
                row = {
                    "pid": s["pid"], "cwd": s["cwd"], "kind": s.get("kind", "background"),
                    "startedAt": int(s["startedAt"]), "sessionId": s["sessionId"], "id": s["id"],
                    "name": s["name"], "status": st,
                }
                if os.environ.get("FAKE_CLAUDE_HIDE_SHORT_ID") == "1":
                    row.pop("id")
                out.append(row)
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0
        if cmd in ("stop", "kill", "rm", "logs", "attach"):
            if len(argv) < 2:
                print(f"fake claude: {cmd} 要一個 id", file=sys.stderr)
                return 1
            s = find(data, argv[1])
            if s is None:
                print(f"fake claude: 找不到 {argv[1]}", file=sys.stderr)
                return 1
            if cmd in ("stop", "kill"):
                s["stopped"] = True
                print(f"Stopped {s['id']} ({s['name']})")
            elif cmd == "rm":
                if status_of(s) in ("busy", "waiting"):
                    print("fake claude: 還在跑，先 stop", file=sys.stderr)
                    return 1
                s["removed"] = True
                print(f"Removed {s['id']} ({s['name']}); conversation kept")
            elif cmd == "logs":
                p = transcript_path(home, s)
                lines = []
                if p.is_file():
                    for raw in p.read_text(encoding="utf-8").splitlines()[-40:]:
                        o = json.loads(raw)
                        for b in (o.get("message") or {}).get("content") or []:
                            if isinstance(b, dict) and b.get("type") == "text":
                                lines.append(b["text"])
                            elif isinstance(b, dict) and b.get("type") == "tool_use":
                                lines.append(f"● {b['name']}({json.dumps(b['input'], ensure_ascii=False)[:80]})")
                print("\n".join(lines[-30:]) or "（沒有輸出）")
            else:
                print("fake claude: attach 只有真的 claude 有")
            return 0
        if "--bg" in argv or "--background" in argv:
            o = parse_bg(argv)
            if o["mode"] and o["mode"] not in ("acceptEdits", "plan", "default", "manual"):
                print(f"fake claude: 不給的權限模式 {o['mode']}", file=sys.stderr)
                return 2
            if o["resume"]:
                s = find(data, o["resume"])
                if s is None:
                    print(f"fake claude: 找不到 session {o['resume']}", file=sys.stderr)
                    return 1
                if status_of(s) in ("busy", "waiting", "idle") and not s.get("stopped"):
                    c = new_session(home, name=s["name"] + " (copy)", agent=s.get("agent"), cwd=s["cwd"], prompt=o["prompt"], sid=None)
                    data["sessions"][c["sessionId"]] = c
                    print(f"Session {s['id']} is still running; started a copy {c['id']}\n  claude attach {c['id']}")
                    return 0
                s["stopped"] = False
                s["turn_start"] = now()
                s["turn_events"] = schedule(followup_script(o["prompt"]), 0)
                s["written"] = 0
                s["turn_done"] = False
                s["status"] = "busy"
                s["speed"] = float(os.environ.get("FAKE_CLAUDE_SPEED", "1") or 1)
                append(transcript_path(home, s), [user_row(s, now(), o["prompt"])])
                print(f"Resumed {s['id']} ({s['name']}) in the background\n  claude attach {s['id']}")
                return 0
            if not o["prompt"]:
                print("fake claude: 要一句任務", file=sys.stderr)
                return 1
            cwd = os.getcwd()
            if o["worktree"]:
                wt = Path(cwd) / ".claude" / "worktrees" / o["worktree"]
                wt.mkdir(parents=True, exist_ok=True)
                cwd = str(wt)
            if o["session_id"]:
                print("warning: --bg manages the session id; ignoring --session-id (use --resume <id> to continue an existing session)",
                      file=sys.stderr)
            s = new_session(home, name=o["name"], agent=o["agent"], cwd=cwd, prompt=o["prompt"], sid=None)
            data["sessions"][s["sessionId"]] = s
            if os.environ.get("FAKE_CLAUDE_QUIET") != "1":
                print(f"Started background session {s['id']} ({s['name']})\n  claude attach {s['id']}  ·  claude logs {s['id']}  ·  claude stop {s['id']}")
            return 0
        print(f"fake claude: 不支援 {' '.join(argv[:3])}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
