"""人按下按鈕之後做的事。每一個函式都先驗證輸入，再呼叫 `cli` 裡固定形狀的指令。

只有 `dispatch()` 與 `talk()` 會開始花錢（開一場新的或接著一場說話），而且都只在人按下按鈕時被呼叫；
這個 app 沒有任何會自己開 session 的路徑（團隊只會「提議」下一棒）。
"""

from __future__ import annotations

import time
import uuid

from . import agents as agents_mod
from . import cli, floor, handoff, ids, robots, transcripts
from .config import Config
from .state import State


class ActionError(Exception):
    def __init__(self, message: str, status: int = 400, detail: dict | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.detail = detail or {}


def _base(cfg: Config) -> list[str]:
    try:
        return cli.base_command(cfg.claude_bin)
    except cli.ClaudeMissing as e:
        raise ActionError(str(e), 503)


# ---------------------------------------------------------------- 派工

def _plan(cfg: Config, state: State, payload: dict) -> dict:
    """驗證＋算出 argv，不動任何東西。回傳 {argv, cwd, problems, warnings, …}。"""
    problems: list[str] = []
    warnings: list[str] = []
    robot_name = ids.robot(payload.get("robot"))
    desk_id = ids.ident(payload.get("desk"), "工作桌 id")
    desk = cfg.desks.get(desk_id)
    if desk is None:
        raise ids.Invalid(f"沒有這張工作桌：{desk_id}")
    proj = cfg.projects[desk.project]
    mode = str(payload.get("permission_mode") or "default")
    if mode not in cli.PERMISSION_MODES:
        raise ids.Invalid(f"權限模式只能是 {', '.join(cli.PERMISSION_MODES)}")
    task = ids.task_text(payload.get("task"))
    raw_name = str(payload.get("name") or "").strip()
    name = ids.display_name(raw_name) if raw_name else default_name(state, robot_name)

    if not proj.path.is_dir():
        problems.append(f"專案資料夾不存在：{proj.path}（改 config.toml）")
    recent = [r for r in state.dispatches().values()
              if r.get("name") == name and time.time() - float(r.get("created_at") or 0) < 24 * 3600]
    if recent:
        problems.append(f"「{name}」這個名字今天用過了。換一個——CLI 不一定給我們 session id，這個 app 要靠名字認出它")
    robot = robots.find_for_project(cfg, robot_name, desk.project) if proj.path.is_dir() else None
    if robot is None:
        elsewhere = robots.find_anywhere(cfg, robot_name)
        if elsewhere is not None and elsewhere.scope == "catalog":
            problems.append(f"{robot_name} 還在倉庫（robots/），先按「複製到這個專案」")
        elif elsewhere is not None:
            problems.append(f"{robot_name} 不在 {proj.name} 的 .claude/agents/ 也不在使用者層；先複製過去")
        else:
            problems.append(f"找不到機器人 {robot_name}")
    else:
        if robot.unsafe:
            problems.append(f"{robot_name} 的定義檔要求 permissionMode: {robot.permission_mode}，這裡不派")
        for p in robot.problems:
            if "不合規則" in p or "不是合法" in p:
                problems.append(p)
        if robot.isolation == "worktree" and not desk.worktree:
            warnings.append("這隻寫了 isolation: worktree，但那只在它被當 subagent 派出時才有用；要隔離請派到有 worktree 的桌子")
    team_id = payload.get("team") or None
    step = payload.get("step")
    if team_id:
        team_id = ids.ident(team_id, "團隊 id")
        if team_id not in cfg.teams:
            raise ids.Invalid(f"沒有這個團隊：{team_id}")
        try:
            step = int(step)
        except (TypeError, ValueError):
            raise ids.Invalid("團隊的第幾棒要是數字")
        if not 0 <= step < len(cfg.teams[team_id].steps):
            raise ids.Invalid("團隊沒有這一棒")
    else:
        step = None
    parent = payload.get("parent") or None
    if parent:
        parent = ids.key(parent)

    try:
        base = cli.base_command(cfg.claude_bin)
    except cli.ClaudeMissing as e:
        problems.append(str(e))
        base = ["claude"]
    session_id = str(uuid.uuid4()) if cfg.pass_session_id else None
    argv = cli.dispatch_argv(
        base,
        robot=robot_name,
        name=name,
        task=task,
        worktree=desk.worktree,
        session_id=session_id,
        permission_mode=mode,
    )
    busy = [r for r in state.dispatches().values() if r.get("desk") == desk_id]
    if desk.worktree and busy:
        warnings.append(
            f"這張桌子（worktree {desk.worktree}）已經派過 {len(busy)} 次。`-w` 同名應該會接著用同一個 worktree"
            "（交棒給審查員就是要這樣），但還沒在你的電腦上確認"
        )
    return {
        "argv": argv,
        "base_len": len(base),  # argv 開頭幾個是「claude 本身」（畫面上只顯示檔名）
        "cwd": str(proj.path),
        "problems": problems,
        "warnings": warnings,
        "robot": robot.as_dict() if robot else {"name": robot_name},
        "desk": {"id": desk.id, "name": desk.name, "worktree": desk.worktree, "path": str(cfg.desk_dir(desk))},
        "name": name,
        "task": task,
        "permission_mode": mode,
        "session_id": session_id,
        "team": team_id,
        "step": step,
        "parent": parent,
        "ok": not problems,
    }


def default_name(state: State, robot_name: str) -> str:
    """`<機器人>-<編號>`，跳過已經用過的名字（這個 app 有時要靠名字認 session）。"""
    records = state.dispatches().values()
    used = {r.get("name") for r in records}
    n = sum(1 for r in records if r.get("robot") == robot_name) + 1
    while f"{robot_name}-{n}" in used:
        n += 1
    return f"{robot_name}-{n}"


def preview(cfg: Config, state: State, payload: dict) -> dict:
    plan = _plan(cfg, state, payload)
    plan = dict(plan)
    plan.pop("session_id", None)
    return plan


def dispatch(cfg: Config, state: State, poller: floor.Poller, payload: dict) -> dict:
    plan = _plan(cfg, state, payload)
    if plan["problems"]:
        raise ActionError("還不能開工：" + "；".join(plan["problems"]), 400, {"plan": plan})
    res = cli.run(plan["argv"], cfg.projects[cfg.desks[plan["desk"]["id"]].project].path, tmp_dir=poller.tmp_dir, hide_console=cfg.hide_console, timeout=90)
    found = floor.ids_from_bg_output(res.stdout)
    # 交棒鏈上「原本的任務」永遠是第一棒的任務，不是上一棒的交棒文字（不然每傳一棒就多包一層）
    origin = plan["task"].strip()
    if plan["parent"]:
        parent_rec = state.dispatch(plan["parent"])
        if parent_rec is None:
            parent_rec = next((r for r in state.dispatches().values() if r.get("session_id") == plan["parent"]), None)
        if parent_rec:
            origin = parent_rec.get("origin_task") or parent_rec.get("task") or origin
    # 我們自己的鑰匙：派工那一刻就決定，不等 CLI。CLI 的 session id 等它出現在清單上才填。
    key = "d-" + uuid.uuid4().hex[:12]
    record = {
        "key": key,
        "session_id": found.get("session_id"),
        "requested_session_id": plan["session_id"],  # 帶了 --session-id 的話；CLI 可能忽略它
        "short_id": found.get("short_id", ""),
        "name": plan["name"],
        "robot": plan["robot"]["name"],
        "robot_color": plan["robot"].get("color") or "",
        "desk": plan["desk"]["id"],
        "cwd": plan["desk"]["path"],
        "task": plan["task"].strip(),
        "origin_task": origin,
        "permission_mode": plan["permission_mode"],
        "team": plan["team"],
        "step": plan["step"],
        "parent": plan["parent"],
        "created_at": time.time(),
        "argv": plan["argv"],
        "returncode": res.returncode,
        "output": (res.stdout + ("\n" + res.stderr if res.stderr else ""))[-2000:],
        "talks": [],
    }
    state.add_dispatch(record)
    poller.kick()
    if not res.ok:
        raise ActionError("claude 回報失敗：" + (res.error or res.stderr.strip()[:500] or res.stdout.strip()[:500] or f"結束碼 {res.returncode}"),
                          502, {"result": res.as_dict(), "key": key})
    return {"key": key, "result": res.as_dict()}


# ---------------------------------------------------------------- 對一隻 agent 做事

def _lookup(state: State, poller: floor.Poller, key: str) -> tuple[dict | None, dict | None]:
    key = ids.key(key)
    card = poller.card(key)
    record = state.dispatch(key)
    if record is None and card and card.get("session_id"):
        for r in state.dispatches().values():
            if r.get("session_id") == card["session_id"]:
                record = r
                break
    if card is None and record is None:
        raise ActionError("找不到這一隻（可能已經從清單移除）", 404)
    return card, record


def _cli_ident(card: dict | None, record: dict | None) -> str:
    """`claude stop/rm/logs` 要的 id：短 id 優先，沒有就用 session UUID（**用 UUID 行不行待確認**）。"""
    for v in ((card or {}).get("short_id"), (record or {}).get("short_id")):
        if v:
            return ids.short_id(v)
    for v in ((card or {}).get("session_id"), (record or {}).get("session_id")):
        if v:
            return ids.session_id(v)
    raise ActionError("不知道這一隻的 id，沒辦法對它下指令", 409)


def _cwd_for(cfg: Config, card: dict | None, record: dict | None):
    from pathlib import Path

    for c in ((card or {}).get("cwd"), (record or {}).get("cwd")):
        if c and Path(c).is_dir():
            return Path(c)
    if record and record.get("desk") in cfg.desks:
        p = cfg.projects[cfg.desks[record["desk"]].project].path
        if p.is_dir():
            return p
    return cfg.home


def stop(cfg: Config, state: State, poller: floor.Poller, key: str) -> dict:
    card, record = _lookup(state, poller, key)
    ident = _cli_ident(card, record)
    base = _base(cfg)
    res = cli.run(cli.stop_argv(base, ident), _cwd_for(cfg, card, record), tmp_dir=poller.tmp_dir, hide_console=cfg.hide_console, timeout=30)
    poller.kick()
    if not res.ok:
        raise ActionError("停不下來：" + (res.error or res.stderr.strip()[:300] or res.stdout.strip()[:300]), 502, {"result": res.as_dict()})
    return {"result": res.as_dict()}


def hide(state: State, poller: floor.Poller, key: str) -> dict:
    """只從這個 app 的畫面收起來（不呼叫 CLI、不刪任何東西；帳本照算）。"""
    _lookup(state, poller, key)
    state.hide(ids.key(key))
    poller.kick()
    return {"hidden": True}


def remove(cfg: Config, state: State, poller: floor.Poller, key: str) -> dict:
    card, record = _lookup(state, poller, key)
    if card and card.get("status") == "gone":
        # CLI 的清單上已經沒有它了，`claude rm` 只會失敗；從畫面收起來就好
        state.hide(ids.key(key))
        poller.kick()
        return {"hidden": True}
    ident = _cli_ident(card, record)
    base = _base(cfg)
    res = cli.run(cli.rm_argv(base, ident), _cwd_for(cfg, card, record), tmp_dir=poller.tmp_dir, hide_console=cfg.hide_console, timeout=60)
    if res.ok:
        state.hide(ids.key(key))
    poller.kick()
    if not res.ok:
        raise ActionError("移除失敗（CLI 說不安全就不會刪；看下面的輸出）：" + (res.stderr.strip()[:300] or res.stdout.strip()[:300] or res.error),
                          502, {"result": res.as_dict()})
    return {"result": res.as_dict()}


def logs(cfg: Config, state: State, poller: floor.Poller, key: str) -> dict:
    card, record = _lookup(state, poller, key)
    ident = _cli_ident(card, record)
    base = _base(cfg)
    res = cli.run(cli.logs_argv(base, ident), _cwd_for(cfg, card, record), tmp_dir=poller.tmp_dir, hide_console=cfg.hide_console, timeout=20)
    return {"text": (res.stdout or res.stderr or res.error)[-20000:], "ok": res.ok}


def talk(cfg: Config, state: State, poller: floor.Poller, key: str, message: str, stop_first: bool) -> dict:
    card, record = _lookup(state, poller, key)
    sid = (card or {}).get("session_id") or (record or {}).get("session_id")
    if not sid:
        raise ActionError("還不知道這一隻的 session id，等它出現在清單上再說話", 409)
    sid = ids.session_id(sid)
    text = ids.task_text(message)
    base = _base(cfg)
    status = (card or {}).get("status", "gone")
    steps = []
    if agents_mod.is_alive(status) and (card or {}).get("kind") == "interactive":
        raise ActionError("這是你在終端機開的 session，它還開著；直接在那個終端機打字（這裡不替你停掉它）", 409)
    if agents_mod.is_alive(status):
        if not stop_first:
            raise ActionError(
                "它還開著。CLI 對開著的 session 用 --resume 會另開一個複本；"
                "勾「先停下來再接著說」，或在終端機用 `claude attach` 直接插話。",
                409,
            )
        ident = _cli_ident(card, record)
        res = cli.run(cli.stop_argv(base, ident), _cwd_for(cfg, card, record), tmp_dir=poller.tmp_dir, hide_console=cfg.hide_console, timeout=30)
        steps.append(res.as_dict())
        if not res.ok:
            raise ActionError("先停的那一步失敗了，沒有送出", 502, {"steps": steps})
        # 等它真的從「開著」變成別的狀態（最多 8 秒）
        deadline = time.time() + 8
        while time.time() < deadline:
            poller.poll_once()
            c = poller.card(ids.key(key))
            if not c or not agents_mod.is_alive(c["status"]):
                break
            time.sleep(0.5)
    res = cli.run(cli.talk_argv(base, session_id=sid, message=text), _cwd_for(cfg, card, record), tmp_dir=poller.tmp_dir, hide_console=cfg.hide_console, timeout=90)
    steps.append(res.as_dict())
    if record:
        talks = list(record.get("talks") or [])
        talks.append({"at": time.time(), "text": text.strip()[:2000], "ok": res.ok})
        state.update_dispatch(record["key"], talks=talks[-20:])
    poller.kick()
    if not res.ok:
        raise ActionError("送不出去：" + (res.error or res.stderr.strip()[:300] or res.stdout.strip()[:300]), 502, {"steps": steps})
    return {"steps": steps}


def rename(state: State, poller: floor.Poller, key: str, name: str | None) -> dict:
    key = ids.key(key)
    clean = ids.display_name(name) if name and str(name).strip() else None
    state.set_alias(key, clean)
    poller.kick()
    return {"key": key, "name": clean}


# ---------------------------------------------------------------- 對話

def conversation(cfg: Config, state: State, poller: floor.Poller, key: str, subagent: str | None, limit: int) -> dict:
    card, record = _lookup(state, poller, key)
    sid = (card or {}).get("session_id") or (record or {}).get("session_id")
    if not sid:
        return {"items": [], "omitted": 0, "error": "還不知道 session id", "subagents": []}
    cwd = (card or {}).get("cwd") or (record or {}).get("cwd")
    path = transcripts.find_transcript(cfg.claude_home, ids.session_id(sid), cwd)
    if path is None:
        return {"items": [], "omitted": 0, "error": "還找不到對話檔（剛派出去的要等幾秒）", "subagents": []}
    subs = transcripts.subagent_files(path)
    sub_list = [
        {"id": s["id"], "description": str(s["meta"].get("description") or ""), "model": str(s["meta"].get("model") or ""),
         "agent_type": str(s["meta"].get("agentType") or "")}
        for s in subs
    ]
    if subagent:
        sub_id = ids.subagent(subagent)
        match = next((s for s in subs if s["id"] == sub_id), None)
        if match is None:
            raise ActionError("找不到這個子 agent", 404)
        conv = transcripts.conversation(match["path"], limit=limit)
    else:
        conv = transcripts.conversation(path, limit=limit, subagents=subs)
    conv["subagents"] = sub_list
    conv["talks"] = (record or {}).get("talks") or []
    conv["record"] = {
        k: (record or {}).get(k)
        for k in ("robot", "desk", "task", "argv", "output", "returncode", "team", "step", "parent", "permission_mode")
    } if record else None
    return conv


# ---------------------------------------------------------------- 交棒

def handoff_draft(cfg: Config, state: State, poller: floor.Poller, key: str, robot_name: str | None, desk_id: str | None) -> dict:
    card, record = _lookup(state, poller, key)
    record = record or {}
    sid = (card or {}).get("session_id") or record.get("session_id")
    report = ""
    first_user = ""
    if sid:
        path = transcripts.find_transcript(cfg.claude_home, ids.session_id(sid), (card or {}).get("cwd") or record.get("cwd"))
        if path is not None:
            s = poller.summarizer.summarize(path)
            report = s.last_text
            first_user = s.first_user_text
    team = cfg.teams.get(record.get("team") or "")
    nxt = handoff.next_step(team, record.get("step")) if team else None
    next_robot = ids.robot(robot_name) if robot_name else (nxt[1].robot if nxt else "")
    prev_desk = (card or {}).get("desk") or record.get("desk")
    if desk_id:
        next_desk = ids.ident(desk_id, "工作桌 id")
    elif nxt and nxt[1].desk:
        next_desk = nxt[1].desk
    else:
        next_desk = prev_desk or (next(iter(cfg.desks)) if cfg.desks else "")
    prev_desk_obj = cfg.desks.get(prev_desk or "")
    task = handoff.compose(
        prev_name=(card or {}).get("name") or record.get("name") or "前一棒",
        prev_robot=record.get("robot") or None,
        original_task=record.get("origin_task") or record.get("task") or first_user,
        report=report,
        prev_desk=prev_desk_obj.name if prev_desk_obj else None,
        prev_dir=str(cfg.desk_dir(prev_desk_obj)) if prev_desk_obj else None,
        team_name=team.name if team else None,
        step_no=(nxt[0] + 1) if nxt else None,
        step_total=len(team.steps) if team else None,
    )
    return {
        "robot": next_robot,
        "desk": next_desk,
        "name": default_name(state, next_robot) if next_robot else "",
        "task": task,
        "team": team.id if (team and nxt) else None,
        "step": nxt[0] if nxt else None,
        "parent": ids.key(key),
        "from": {"name": (card or {}).get("name") or record.get("name"), "robot": record.get("robot"), "status": (card or {}).get("status")},
        "report_found": bool(report),
    }


def team_start_draft(cfg: Config, state: State, team_id: str, desk_id: str | None) -> dict:
    """把一個團隊拖到桌子上：第一棒的派工草稿（還是要人按開工）。"""
    team_id = ids.ident(team_id, "團隊 id")
    team = cfg.teams.get(team_id)
    if team is None:
        raise ActionError("沒有這個團隊", 404)
    first = team.steps[0]
    # 人拖到哪張桌子就用哪張；沒拖（用點的）才用團隊寫好的
    desk = ids.ident(desk_id, "工作桌 id") if desk_id else (first.desk or next(iter(cfg.desks), ""))
    return {
        "robot": first.robot,
        "desk": desk,
        "name": default_name(state, first.robot),
        "task": "",
        "team": team.id,
        "step": 0,
        "parent": None,
    }
