"""設定：只有一個檔 `config.toml`（不進版控），沒有就讀 `config.example.toml`。

環境變數可以蓋過幾個東西（測試與 demo 用）：
- `AV_CONFIG`：設定檔路徑
- `AV_HOME`：這個 app 自己的狀態資料夾（預設 repo 底下的 `var/`）
- `CLAUDE_BIN`：要呼叫哪一支 claude（`.py` 結尾會用目前的 python 跑，給假的 claude 用）
- `CLAUDE_CONFIG_DIR`：Claude Code 自己的資料夾（預設 `~/.claude`；Claude Code 也認這個變數）
"""

from __future__ import annotations

import os
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import ids
from .pricing import PriceTable

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Project:
    id: str
    name: str
    path: Path


@dataclass
class Desk:
    id: str
    name: str
    project: str
    worktree: str | None = None
    note: str = ""


@dataclass
class TeamStep:
    robot: str
    desk: str | None = None


@dataclass
class Team:
    id: str
    name: str
    steps: list[TeamStep]
    note: str = ""


@dataclass
class Config:
    source: Path | None
    port: int = 8791
    claude_bin: str = ""
    poll_seconds: float = 3.0
    idle_poll_seconds: float = 30.0
    pass_session_id: bool = False
    show_other_sessions: bool = True
    hide_finished_after_hours: float = 12.0
    hide_console: bool = True
    home: Path = field(default_factory=lambda: REPO_ROOT / "var")
    claude_home: Path = field(default_factory=lambda: Path.home() / ".claude")
    catalog_dir: Path = field(default_factory=lambda: REPO_ROOT / "robots")
    projects: dict[str, Project] = field(default_factory=dict)
    desks: dict[str, Desk] = field(default_factory=dict)
    teams: dict[str, Team] = field(default_factory=dict)
    prices: PriceTable = field(default_factory=PriceTable)
    warnings: list[str] = field(default_factory=list)

    # ---- 衍生 ----
    def desk_dir(self, desk: Desk) -> Path:
        """這張桌子的 agent 實際在哪個資料夾做事。

        有 worktree 的桌子＝`claude -w <名字>` 開的 worktree，Claude Code 放在
        `<專案>/.claude/worktrees/<名字>`（**待在擁有者電腦上確認**）。
        """
        root = self.projects[desk.project].path
        if desk.worktree:
            return root / ".claude" / "worktrees" / desk.worktree
        return root

    def user_agents_dir(self) -> Path:
        return self.claude_home / "agents"

    def project_agents_dir(self, project_id: str) -> Path:
        return self.projects[project_id].path / ".claude" / "agents"


def _bool(v: object, default: bool) -> bool:
    if isinstance(v, bool):
        return v
    return default


def load(path: Path | None = None) -> Config:
    """讀設定。設定有錯的那一項跳過並記在 `warnings`，不讓整個 app 起不來。"""
    if path is None:
        env = os.environ.get("AV_CONFIG")
        if env:
            path = Path(env)
        elif (REPO_ROOT / "config.toml").exists():
            path = REPO_ROOT / "config.toml"
        else:
            path = REPO_ROOT / "config.example.toml"
    data: dict = {}
    warnings: list[str] = []
    if path and path.exists():
        with open(path, "rb") as f:  # tomllib 只吃 bytes；檔案本身是 UTF-8
            data = tomllib.load(f)
    else:
        warnings.append(f"找不到設定檔 {path}，用空的設定")

    server = data.get("server", {}) or {}
    claude = data.get("claude", {}) or {}
    cfg = Config(source=path)
    try:
        cfg.port = int(server.get("port", cfg.port))
    except (TypeError, ValueError):
        warnings.append("server.port 不是數字，用 8791")
    cfg.claude_bin = str(claude.get("bin", "") or "")
    cfg.poll_seconds = max(1.0, float(claude.get("poll_seconds", cfg.poll_seconds)))
    cfg.idle_poll_seconds = max(cfg.poll_seconds, float(claude.get("idle_poll_seconds", cfg.idle_poll_seconds)))
    cfg.pass_session_id = _bool(claude.get("pass_session_id"), False)
    cfg.show_other_sessions = _bool(claude.get("show_other_sessions"), True)
    cfg.hide_console = _bool(claude.get("hide_console"), True)
    try:
        cfg.hide_finished_after_hours = max(0.0, float(claude.get("hide_finished_after_hours", 12)))
    except (TypeError, ValueError):
        warnings.append("claude.hide_finished_after_hours 不是數字，用 12")

    home_env = os.environ.get("AV_HOME")
    if home_env:
        cfg.home = Path(home_env)
    claude_dir = os.environ.get("CLAUDE_CONFIG_DIR") or claude.get("config_dir")
    if claude_dir:
        cfg.claude_home = Path(str(claude_dir)).expanduser()
    bin_env = os.environ.get("CLAUDE_BIN")
    if bin_env:
        cfg.claude_bin = bin_env

    for raw in data.get("projects", []) or []:
        try:
            pid = ids.ident(raw.get("id"), "專案 id")
            p = Project(id=pid, name=str(raw.get("name") or pid), path=Path(str(raw["path"])).expanduser())
            cfg.projects[pid] = p
        except (ids.Invalid, KeyError, TypeError) as e:
            warnings.append(f"projects 有一項看不懂，跳過：{e}")

    for raw in data.get("desks", []) or []:
        try:
            did = ids.ident(raw.get("id"), "工作桌 id")
            proj = ids.ident(raw.get("project"), "專案 id")
            if proj not in cfg.projects:
                raise ids.Invalid(f"工作桌 {did} 的專案 {proj} 沒有在 projects 裡")
            wt = raw.get("worktree")
            cfg.desks[did] = Desk(
                id=did,
                name=str(raw.get("name") or did),
                project=proj,
                worktree=ids.worktree(wt) if wt else None,
                note=str(raw.get("note") or ""),
            )
        except (ids.Invalid, TypeError) as e:
            warnings.append(f"desks 有一項看不懂，跳過：{e}")

    for raw in data.get("teams", []) or []:
        try:
            tid = ids.ident(raw.get("id"), "團隊 id")
            steps = []
            for s in raw.get("steps", []) or []:
                if isinstance(s, str):
                    steps.append(TeamStep(robot=ids.robot(s)))
                else:
                    d = s.get("desk")
                    if d and d not in cfg.desks:
                        raise ids.Invalid(f"團隊 {tid} 的工作桌 {d} 不存在")
                    steps.append(TeamStep(robot=ids.robot(s.get("robot")), desk=d or None))
            if not steps:
                raise ids.Invalid(f"團隊 {tid} 沒有任何一棒")
            cfg.teams[tid] = Team(id=tid, name=str(raw.get("name") or tid), steps=steps, note=str(raw.get("note") or ""))
        except (ids.Invalid, TypeError, AttributeError) as e:
            warnings.append(f"teams 有一項看不懂，跳過：{e}")

    cfg.prices = PriceTable(data.get("prices") or {})
    cfg.warnings = warnings
    return cfg


def python_exe() -> str:
    return sys.executable
