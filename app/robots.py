"""機器人架：讀 Claude Code 原生的 agent 定義檔（`.claude/agents/*.md`、`~/.claude/agents/*.md`）。

機器人＝一個 `.md`：YAML frontmatter（name、description 必填；tools、model、effort、maxTurns、color…）
＋內文（它的 prompt）。這裡**不發明自己的格式**：哪天不用這個 app 了，機器人照樣在 `claude --agent` 裡能用。

三個來源：
- `project`：某個專案的 `.claude/agents/`（派到那個專案的桌子時能用）
- `user`：使用者層 `~/.claude/agents/`（每個專案都能用）
- `catalog`：這個 repo 的 `robots/`（倉庫；要先「複製到專案」才能派）
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import ids
from .config import Config

UNSAFE_PERMISSION_MODES = ("bypassPermissions", "dontAsk")
# 這個 app 寫機器人時只寫這些欄位；permissionMode 永遠不寫
WRITABLE_KEYS = ("name", "description", "tools", "model", "effort", "maxTurns", "color", "isolation", "omitClaudeMd")
MODELS = ("inherit", "haiku", "sonnet", "opus", "fable")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
COLORS = ("red", "blue", "green", "yellow", "purple", "orange", "pink", "cyan")


@dataclass
class Robot:
    name: str
    description: str
    scope: str  # "project" | "user" | "catalog"
    project: str | None
    path: Path
    model: str = ""
    tools: list[str] = field(default_factory=list)
    color: str = ""
    max_turns: int | None = None
    effort: str = ""
    isolation: str = ""
    omit_claude_md: bool = False
    permission_mode: str = ""
    body: str = ""
    problems: list[str] = field(default_factory=list)

    @property
    def unsafe(self) -> bool:
        return self.permission_mode in UNSAFE_PERMISSION_MODES

    def as_dict(self, with_body: bool = False) -> dict:
        d = {
            "name": self.name,
            "description": self.description,
            "scope": self.scope,
            "project": self.project,
            "file": self.path.name,
            "model": self.model,
            "tools": self.tools,
            "color": self.color,
            "max_turns": self.max_turns,
            "effort": self.effort,
            "isolation": self.isolation,
            "omit_claude_md": self.omit_claude_md,
            "permission_mode": self.permission_mode,
            "unsafe": self.unsafe,
            "problems": self.problems,
        }
        if with_body:
            d["body"] = self.body
        return d


def split_frontmatter(text: str) -> tuple[dict, str, str]:
    """回傳 (frontmatter, body, 錯誤)。"""
    t = text.lstrip("\ufeff")
    if not t.startswith("---"):
        return {}, t, "沒有 YAML frontmatter（檔案要用 --- 開頭）"
    lines = t.splitlines(keepends=True)
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        return {}, t, "frontmatter 沒有結尾的 ---"
    head = "".join(lines[1:end])
    body = "".join(lines[end + 1:]).lstrip("\n")
    try:
        data = yaml.safe_load(head) or {}
    except yaml.YAMLError as e:
        return {}, body, f"frontmatter 不是合法的 YAML：{str(e).splitlines()[0]}"
    if not isinstance(data, dict):
        return {}, body, "frontmatter 不是 key: value 的形狀"
    return data, body, ""


def _tools(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return [t.strip() for t in str(value).split(",") if t.strip()]


def parse_file(path: Path, scope: str, project: str | None) -> Robot | None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    data, body, err = split_frontmatter(text)
    problems = [err] if err else []
    raw_name = str(data.get("name") or path.stem).strip()
    if not ids.ROBOT_RE.match(raw_name):
        problems.append(f"名字 {raw_name!r} 不合規則，不能派")
    desc = str(data.get("description") or "").strip()
    if not desc:
        problems.append("沒有 description（Claude Code 規定必填）")
    perm = str(data.get("permissionMode") or "").strip()
    if perm in UNSAFE_PERMISSION_MODES:
        problems.append(f"定義檔要求 permissionMode: {perm}——這個 app 不派會跳過權限的機器人")
    mt = data.get("maxTurns")
    try:
        max_turns = int(mt) if mt is not None else None
    except (TypeError, ValueError):
        max_turns = None
        problems.append("maxTurns 不是數字")
    return Robot(
        name=raw_name,
        description=desc,
        scope=scope,
        project=project,
        path=path,
        model=str(data.get("model") or ""),
        tools=_tools(data.get("tools")),
        color=str(data.get("color") or ""),
        max_turns=max_turns,
        effort=str(data.get("effort") or ""),
        isolation=str(data.get("isolation") or ""),
        omit_claude_md=bool(data.get("omitClaudeMd")),
        permission_mode=perm,
        body=body,
        problems=problems,
    )


def list_dir(d: Path, scope: str, project: str | None) -> list[Robot]:
    if not d.is_dir():
        return []
    out = []
    for p in sorted(d.glob("*.md")):
        if p.name.lower() == "readme.md":
            continue
        r = parse_file(p, scope, project)
        if r is not None:
            out.append(r)
    return out


def shelf(cfg: Config) -> dict:
    return {
        "user": [r.as_dict() for r in list_dir(cfg.user_agents_dir(), "user", None)],
        "projects": {
            pid: [r.as_dict() for r in list_dir(cfg.project_agents_dir(pid), "project", pid)]
            for pid in cfg.projects
        },
        "catalog": [r.as_dict() for r in list_dir(cfg.catalog_dir, "catalog", None)],
    }


def find_for_project(cfg: Config, name: str, project_id: str) -> Robot | None:
    """派到某個專案時，`claude --agent <name>` 會找到的那一隻：專案的優先，再找使用者層的。"""
    name = ids.robot(name)
    for r in list_dir(cfg.project_agents_dir(project_id), "project", project_id):
        if r.name == name:
            return r
    for r in list_dir(cfg.user_agents_dir(), "user", None):
        if r.name == name:
            return r
    return None


def find_anywhere(cfg: Config, name: str) -> Robot | None:
    name = ids.robot(name)
    for pid in cfg.projects:
        for r in list_dir(cfg.project_agents_dir(pid), "project", pid):
            if r.name == name:
                return r
    for r in list_dir(cfg.user_agents_dir(), "user", None) + list_dir(cfg.catalog_dir, "catalog", None):
        if r.name == name:
            return r
    return None


def copy_catalog(cfg: Config, project_id: str, names: list[str] | None = None, overwrite: bool = False) -> dict:
    """把 repo 的 `robots/` 複製到專案的 `.claude/agents/`。預設不覆蓋已經有的。"""
    project_id = ids.ident(project_id, "專案 id")
    if project_id not in cfg.projects:
        raise ids.Invalid(f"沒有這個專案：{project_id}")
    proj = cfg.projects[project_id]
    if not proj.path.is_dir():
        raise ids.Invalid(f"專案資料夾不存在：{proj.path}")
    wanted = {ids.robot(n) for n in names} if names else None
    dest = cfg.project_agents_dir(project_id)
    dest.mkdir(parents=True, exist_ok=True)
    copied, skipped = [], []
    for r in list_dir(cfg.catalog_dir, "catalog", None):
        if wanted is not None and r.name not in wanted:
            continue
        if r.unsafe or not ids.ROBOT_RE.match(r.name):
            skipped.append({"name": r.name, "why": "定義檔有問題"})
            continue
        target = dest / f"{r.name}.md"
        if target.exists() and not overwrite:
            skipped.append({"name": r.name, "why": "專案裡已經有同名的（沒有覆蓋）"})
            continue
        shutil.copyfile(r.path, target)
        copied.append(r.name)
    return {"copied": copied, "skipped": skipped, "dest": str(dest)}


def render(fields: dict, body: str) -> str:
    """機器人 → `.md` 的文字（只寫 WRITABLE_KEYS）。"""
    data = {}
    for k in WRITABLE_KEYS:
        v = fields.get(k)
        if v in (None, "", [], False):
            continue
        data[k] = v
    head = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False).strip()
    return f"---\n{head}\n---\n\n{body.strip()}\n"


def save(cfg: Config, project_id: str | None, payload: dict, overwrite: bool = False) -> Path:
    """從畫面新增／修改一隻機器人。project_id=None → 寫到使用者層 `~/.claude/agents/`。"""
    name = ids.robot(payload.get("name"))
    desc = " ".join(str(payload.get("description") or "").split())
    if not desc:
        raise ids.Invalid("description 必填：Claude Code 靠它決定什麼時候派這隻")
    if len(desc) > 500:
        raise ids.Invalid("description 太長（最多 500 字）")
    body = str(payload.get("body") or "").replace("\r\n", "\n")
    if not body.strip():
        raise ids.Invalid("內文（它的 prompt）不能是空的")
    if len(body) > 20000:
        raise ids.Invalid("內文太長（最多 20000 字）")
    model = str(payload.get("model") or "").strip()
    if model and model not in MODELS:
        raise ids.Invalid(f"model 只能是 {', '.join(MODELS)}")
    effort = str(payload.get("effort") or "").strip()
    if effort and effort not in EFFORTS:
        raise ids.Invalid(f"effort 只能是 {', '.join(EFFORTS)}")
    color = str(payload.get("color") or "").strip()
    if color and color not in COLORS:
        raise ids.Invalid(f"color 只能是 {', '.join(COLORS)}")
    tools = _tools(payload.get("tools"))
    for t in tools:
        if not all(ch.isalnum() or ch in "_-()*: ." for ch in t):
            raise ids.Invalid(f"工具名稱看不懂：{t!r}")
    max_turns = payload.get("maxTurns")
    if max_turns not in (None, ""):
        try:
            max_turns = int(max_turns)
        except (TypeError, ValueError):
            raise ids.Invalid("maxTurns 要是數字")
        if not 1 <= max_turns <= 500:
            raise ids.Invalid("maxTurns 要在 1～500 之間")
    else:
        max_turns = None
    isolation = "worktree" if payload.get("isolation") == "worktree" else ""
    fields = {
        "name": name,
        "description": desc,
        "tools": ", ".join(tools) if tools else None,
        "model": model or None,
        "effort": effort or None,
        "maxTurns": max_turns,
        "color": color or None,
        "isolation": isolation or None,
        "omitClaudeMd": bool(payload.get("omitClaudeMd")) or None,
    }
    if project_id:
        project_id = ids.ident(project_id, "專案 id")
        if project_id not in cfg.projects:
            raise ids.Invalid(f"沒有這個專案：{project_id}")
        if not cfg.projects[project_id].path.is_dir():
            raise ids.Invalid("專案資料夾不存在")
        dest = cfg.project_agents_dir(project_id)
    else:
        dest = cfg.user_agents_dir()
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / f"{name}.md"
    if target.exists() and not overwrite:
        raise ids.Invalid(f"{target.name} 已經有了；要覆蓋請勾「覆蓋」")
    tmp = target.with_suffix(".md.tmp")
    tmp.write_text(render(fields, body), encoding="utf-8", newline="\n")
    os.replace(tmp, target)
    return target
