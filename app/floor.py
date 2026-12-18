"""地板：把 CLI 的清單、這個 app 記的派工、對話檔的摘要，組成畫面要的一份快照。

**整個 server 只有一個輪詢器**（`Poller`），不是每個分頁各問一次：
有人在看畫面（最近 60 秒內有人拿快照）時每 `poll_seconds` 問一次 `claude agents --json --all`，
沒人在看時退到 `idle_poll_seconds`。按了按鈕（派工、停、插話）會立刻多問一次。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

from . import agents as agents_mod
from . import cli, handoff, transcripts
from .config import Config
from .state import State

FINISHED = ("completed", "stopped", "failed", "gone")
STARTING_GRACE = 45.0  # 派出去之後多久還沒出現在清單裡，才算「不在清單」
VIEWER_WINDOW = 60.0
LOBBY_LIMIT = 40


def norm(p: str | Path) -> str:
    s = os.path.normcase(os.path.normpath(str(p)))
    return s.rstrip("\\/") or s


def _under(child: str, parent: str) -> bool:
    return child == parent or child.startswith(parent + os.sep)


class Poller:
    def __init__(self, cfg: Config, state: State, summarizer: transcripts.Summarizer) -> None:
        self.cfg = cfg
        self.state = state
        self.summarizer = summarizer
        self._snapshot: dict = {"rev": "", "cards": {}, "desks": [], "lobby": [], "cli": {"ok": False, "error": "還沒問過"}}
        self._agents: list[dict] = []
        self._cli: dict = {"ok": False, "error": "還沒問過", "checked_at": None}
        self._lock = threading.Lock()
        self._poll_lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._last_viewer = 0.0
        self._thread: threading.Thread | None = None
        self.tmp_dir = cli.new_tmp_dir(cfg.home)

    # ---- 執行緒
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        cli.clean_tmp(self.tmp_dir)
        self._thread = threading.Thread(target=self._loop, name="av-poller", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def kick(self) -> None:
        self._wake.set()

    def touch(self) -> None:
        self._last_viewer = time.time()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.poll_once()
            except Exception as e:  # 輪詢器不能死；錯誤放進快照給人看
                with self._lock:
                    self._cli = {"ok": False, "error": f"輪詢出錯：{e}", "checked_at": time.time()}
            watching = time.time() - self._last_viewer < VIEWER_WINDOW
            wait = self.cfg.poll_seconds if watching else self.cfg.idle_poll_seconds
            self._wake.wait(wait)
            self._wake.clear()

    # ---- 一次
    def poll_once(self) -> dict:
        with self._poll_lock:
            agents, cli_info = self._ask_cli()
            with self._lock:
                self._agents = agents
                self._cli = cli_info
            snap = self._build(agents, cli_info)
            with self._lock:
                self._snapshot = snap
            return snap

    def _ask_cli(self) -> tuple[list[dict], dict]:
        now = time.time()
        try:
            base = cli.base_command(self.cfg.claude_bin)
        except cli.ClaudeMissing as e:
            return [], {"ok": False, "error": str(e), "checked_at": now, "bin": self.cfg.claude_bin or "claude"}
        res = cli.run(cli.agents_argv(base, True), self.cfg.home, tmp_dir=self.tmp_dir, hide_console=self.cfg.hide_console, timeout=30)
        if not res.ok:
            # 舊版可能不認 --all：退回不帶
            res2 = cli.run(cli.agents_argv(base, False), self.cfg.home, tmp_dir=self.tmp_dir, hide_console=self.cfg.hide_console, timeout=30)
            if res2.ok:
                res = res2
        if not res.ok:
            msg = res.error or (res.stderr or res.stdout).strip()[:300] or f"結束碼 {res.returncode}"
            if res.timed_out:
                msg = "`claude agents --json` 30 秒沒回來"
            return [], {"ok": False, "error": msg, "checked_at": now, "bin": base[-1]}
        try:
            agents = agents_mod.parse(res.stdout)
        except ValueError as e:
            return [], {"ok": False, "error": f"`claude agents --json` 的輸出看不懂：{e}", "checked_at": now, "bin": base[-1]}
        return agents, {"ok": True, "error": "", "checked_at": now, "bin": base[-1]}

    def snapshot(self) -> dict:
        with self._lock:
            return self._snapshot

    def agents(self) -> list[dict]:
        with self._lock:
            return list(self._agents)

    def card(self, key: str) -> dict | None:
        with self._lock:
            return self._snapshot.get("cards", {}).get(key)

    # ---- 組快照
    def _build(self, agents: list[dict], cli_info: dict) -> dict:
        cfg = self.cfg
        now = time.time()
        records = self.state.dispatches()
        aliases = self.state.aliases()
        hidden = self.state.hidden()

        entries: dict[str, dict] = {}
        matched_records: set[str] = set()

        for a in agents:
            sid = a["session_id"]
            if not sid:
                continue
            rk = self._match(records, a, matched_records)
            if rk is not None:
                matched_records.add(rk)
                changes = {}
                if not records[rk].get("session_id"):
                    changes["session_id"] = sid
                if a["short_id"] and not records[rk].get("short_id"):
                    changes["short_id"] = a["short_id"]
                if changes:
                    self.state.update_dispatch(rk, **changes)
                    records[rk].update(changes)
            # 從這裡派的，鑰匙是派工時就決定的 key（畫面、別名、交棒都用它）；外面開的用 session id
            key = rk or sid
            entries[key] = {"agent": a, "record": records.get(rk) if rk else None, "record_key": rk}

        for rk, r in records.items():
            if rk in matched_records or rk in entries:
                continue
            key = rk
            age = now - float(r.get("created_at") or 0)
            status = "starting" if age < STARTING_GRACE and r.get("returncode") in (0, None) else "gone"
            if r.get("returncode") not in (0, None):
                status = "failed"
            entries[key] = {"agent": None, "record": r, "record_key": rk, "status": status}

        all_cards: dict[str, dict] = {}
        for key, e in entries.items():
            card = self._card(key, e, aliases)
            if card is not None:
                all_cards[key] = card
        # 帳本算全部（收起來的、很久以前做完的也是今天花的錢）；地板只放還值得看的
        meter = self._meter(all_cards)
        cutoff = now - cfg.hide_finished_after_hours * 3600 if cfg.hide_finished_after_hours > 0 else None
        cards: dict[str, dict] = {}
        tucked = 0
        for key, card in all_cards.items():
            rk = entries[key]["record_key"]
            if key in hidden or (rk and rk in hidden):
                tucked += 1
                continue
            last = card["last_ts"] or card["started_at"] or now
            if cutoff and card["status"] in FINISHED and last < cutoff:
                tucked += 1
                continue
            cards[key] = card

        # 放到桌子上
        desks_out = []
        placed: set[str] = set()
        for desk in cfg.desks.values():
            proj = cfg.projects[desk.project]
            ddir = cfg.desk_dir(desk)
            here = [k for k, c in cards.items() if c["desk"] == desk.id]
            placed.update(here)
            here.sort(key=lambda k: cards[k]["started_at"] or 0)
            desks_out.append(
                {
                    "id": desk.id,
                    "name": desk.name,
                    "note": desk.note,
                    "project": desk.project,
                    "project_name": proj.name,
                    "project_path": str(proj.path),
                    "project_exists": proj.path.is_dir(),
                    "worktree": desk.worktree,
                    "path": str(ddir),
                    "cards": here,
                }
            )
        lobby = [k for k in cards if k not in placed]
        if not cfg.show_other_sessions:
            lobby = [k for k in lobby if cards[k]["robot"]]
        lobby.sort(key=lambda k: (cards[k]["status"] not in ("needs_input", "working", "idle"), -(cards[k]["started_at"] or 0)))
        lobby = lobby[:LOBBY_LIMIT]
        visible = set(placed) | set(lobby)
        cards = {k: v for k, v in cards.items() if k in visible}

        counts: dict[str, int] = {}
        for c in cards.values():
            counts[c["status"]] = counts.get(c["status"], 0) + 1

        snap = {
            "cli": cli_info,
            "desks": desks_out,
            "lobby": lobby,
            "cards": cards,
            "counts": counts,
            "tucked": tucked,
            "meter": meter,
            "teams": self._teams(),
            "warnings": list(cfg.warnings),
        }
        body = json.dumps(snap, sort_keys=True, ensure_ascii=False, default=str)
        snap["rev"] = hashlib.sha1(body.encode("utf-8")).hexdigest()[:16]
        snap["generated_at"] = now
        return snap

    def _match(self, records: dict, a: dict, taken: set[str]) -> str | None:
        """CLI 清單上的一行 → 這個 app 記的哪一次派工。

        依序：session id 一樣 → 短 id 一樣（或是 session id 的開頭）→ 名字一樣、時間對得上、在同一個專案裡。
        2.1.352 的 `--bg` 會忽略 `--session-id`，所以多半靠後兩種（**短 id 的格式待確認**）。
        """
        sid = a["session_id"]
        compact = sid.replace("-", "")
        for rk, r in records.items():
            if rk not in taken and sid in (r.get("session_id"), r.get("requested_session_id")):
                return rk
        for rk, r in records.items():
            if rk in taken or (r.get("session_id") and r.get("session_id") != sid):
                continue
            short = str(r.get("short_id") or "").lower()
            if not short:
                continue
            if short == a["short_id"].lower() or (len(short) >= 6 and compact.startswith(short.replace("-", ""))):
                return rk
        if not a["name"]:
            return None
        best = None
        for rk, r in records.items():
            if rk in taken or r.get("session_id") or r.get("name") != a["name"]:
                continue
            created = float(r.get("created_at") or 0)
            started = a["started_at"] or 0
            if started and not (created - 30 <= started <= created + 600):
                continue
            proj = self.cfg.projects.get(self.cfg.desks[r["desk"]].project) if r.get("desk") in self.cfg.desks else None
            if proj and a["cwd"] and not _under(norm(a["cwd"]), norm(proj.path)):
                continue
            if best is None or created > float(records[best].get("created_at") or 0):
                best = rk
        return best

    def _desk_of(self, record: dict | None, cwd: str) -> str | None:
        cfg = self.cfg
        if record and record.get("desk") in cfg.desks:
            return record["desk"]
        if not cwd:
            return None
        c = norm(cwd)
        for d in cfg.desks.values():
            if d.worktree and _under(c, norm(cfg.desk_dir(d))):
                return d.id
        for d in cfg.desks.values():
            if not d.worktree and _under(c, norm(cfg.projects[d.project].path)):
                return d.id
        return None

    def _card(self, key: str, e: dict, aliases: dict) -> dict | None:
        cfg = self.cfg
        a = e["agent"]
        r = e["record"] or {}
        sid = (a or {}).get("session_id") or r.get("session_id") or ""
        cwd = (a or {}).get("cwd") or r.get("cwd") or ""
        status = a["status"] if a else e.get("status", "gone")
        status_raw = a["status_raw"] if a else ""
        tpath = transcripts.find_transcript(cfg.claude_home, sid, cwd) if sid else None
        summary = self.summarizer.summarize(tpath) if tpath else transcripts.Summary()
        totals = transcripts.Totals()
        totals.merge(summary.totals)
        by_day: dict[str, transcripts.Totals] = {}
        for day, t in summary.by_day.items():
            by_day.setdefault(day, transcripts.Totals()).merge(t)
        subs = transcripts.subagent_files(tpath) if tpath else []
        sub_out = []
        for sa in subs:
            ss = self.summarizer.summarize(sa["path"])
            totals.merge(ss.totals)
            for day, t in ss.by_day.items():
                by_day.setdefault(day, transcripts.Totals()).merge(t)
            sub_out.append(
                {
                    "id": sa["id"],
                    "description": str(sa["meta"].get("description") or ""),
                    "agent_type": str(sa["meta"].get("agentType") or ""),
                    "model": str(sa["meta"].get("model") or ""),
                    "usd": round(ss.totals.usd, 6),
                    "output": ss.totals.output,
                    "finished": bool(sa["meta"].get("finished")),
                }
            )
        robot = r.get("robot") or ""
        robot_color = r.get("robot_color") or ""
        desk = self._desk_of(r or None, cwd)
        started = (a or {}).get("started_at") or r.get("created_at")
        cur = summary.current_tool() if status in ("working", "needs_input") else None
        last = summary.last_activity or {}
        if cur:
            line = {"kind": "tool", **cur}
        elif last.get("kind") == "text":
            line = last
        elif summary.last_text:
            line = {"kind": "text", "text": " ".join(summary.last_text.split())[:200]}
        elif last:
            line = last
        else:
            line = {"kind": "none", "text": ""}
        alive = agents_mod.is_alive(status)
        kind = (a or {}).get("kind") or ("background" if r else "")
        team = cfg.teams.get(r.get("team") or "")
        nxt = handoff.next_step(team, r.get("step")) if team else None
        team_info = None
        if team:
            team_info = {
                "id": team.id,
                "name": team.name,
                "step": r.get("step"),
                "total": len(team.steps),
                "next": {"robot": nxt[1].robot, "desk": nxt[1].desk} if nxt else None,
            }
        today = transcripts.today()
        return {
            "key": key,
            "session_id": sid,
            "short_id": (a or {}).get("short_id") or r.get("short_id") or "",
            "name": aliases.get(key) or (a or {}).get("name") or r.get("name") or (sid[:8] if sid else key),
            "cli_name": (a or {}).get("name") or r.get("name") or "",
            "aliased": key in aliases,
            "robot": robot,
            "robot_color": robot_color,
            "desk": desk,
            "cwd": cwd,
            "kind": kind,
            "status": status,
            "status_raw": status_raw,
            "status_word": agents_mod.WORDS.get(status, status),
            "started_at": started,
            "last_ts": summary.last_ts,
            "line": line,
            "task": (r.get("task") or summary.first_user_text or "")[:300],
            "tokens": totals.as_dict(),
            "today": by_day.get(today, transcripts.Totals()).as_dict(),
            "cli_usd": summary.cli_cost_usd(),
            "context_tokens": summary.context_tokens,
            "models": sorted(summary.models),
            "tool_calls": summary.tool_calls,
            "subagents": sub_out,
            "has_transcript": tpath is not None,
            "dispatched": bool(r),
            "parent": r.get("parent"),
            "team": team_info,
            "permission_mode": r.get("permission_mode") or "",
            "can": {
                "talk": bool(sid) and status not in ("starting",) and not (alive and kind == "interactive"),
                "stop": alive and kind != "interactive" and status != "starting",
                "rm": (not alive) and kind != "interactive" and bool(sid or r.get("short_id")),
                "hide": not alive,
                "handoff": status not in ("working", "starting"),
            },
            "alive": alive,
        }

    def _meter(self, cards: dict) -> dict:
        robots: dict[str, dict] = {}
        total = transcripts.Totals()
        today = transcripts.Totals()
        cli_total = 0.0
        for c in cards.values():
            t = transcripts.Totals(**{k: c["tokens"][k] for k in ("input", "output", "cache_read", "cache_write", "usd", "unpriced")})
            total.merge(t)
            today.merge(transcripts.Totals(**{k: c["today"][k] for k in ("input", "output", "cache_read", "cache_write", "usd", "unpriced")}))
            if c["cli_usd"]:
                cli_total += c["cli_usd"]
            name = c["robot"] or ""
            row = robots.setdefault(name, {"robot": name, "color": c["robot_color"], "sessions": 0, "totals": transcripts.Totals()})
            row["sessions"] += 1
            row["totals"].merge(t)
        rows = sorted(robots.values(), key=lambda x: -x["totals"].usd)
        return {
            "date": transcripts.today(),
            "today": today.as_dict(),
            "total": total.as_dict(),
            "cli_usd_total": round(cli_total, 6),
            "robots": [{**r, "totals": r["totals"].as_dict()} for r in rows],
            "prices": self.cfg.prices.as_rows(),
        }

    def _teams(self) -> list[dict]:
        out = []
        for t in self.cfg.teams.values():
            out.append(
                {
                    "id": t.id,
                    "name": t.name,
                    "note": t.note,
                    "steps": [{"robot": s.robot, "desk": s.desk} for s in t.steps],
                }
            )
        return out


_SHORT_HINT = re.compile(r"claude\s+(?:attach|logs|stop|rm)\s+([A-Za-z0-9][A-Za-z0-9_-]{2,63})")
_LONE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{3,63}$")
_UUID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")


def ids_from_bg_output(stdout: str) -> dict:
    """`claude --bg` 印出來的東西裡找 id（**格式沒在真的機器上看過**，只是盡量找）。"""
    out = {}
    text = stdout or ""
    u = _UUID.search(text)
    if u:
        out["session_id"] = u.group(0).lower()
    m = _SHORT_HINT.search(text)
    if m:
        out["short_id"] = m.group(1)
    else:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if lines and _LONE_ID.match(lines[-1]) and not u:
            out["short_id"] = lines[-1]  # 只印一個 id 的那種輸出
    return out


def desk_path(cfg: Config, desk_id: str) -> Path:
    return cfg.desk_dir(cfg.desks[desk_id])
