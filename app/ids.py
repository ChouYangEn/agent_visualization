"""所有從外面進來的名字與 id，在拼進路徑或 argv 之前都先過這裡。

規則刻意很窄：寧可擋掉一個奇怪但無害的名字，也不要讓 `..`、`/`、開頭的 `-` 溜進去。
"""

from __future__ import annotations

import re

# 機器人名字：Claude Code 的 agent 名稱（檔名＝名字），英數、底線、連字號
ROBOT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
# 工作桌、專案、團隊的 id（只在設定檔裡出現）
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
# git worktree 名字（claude -w <名字>）：多允許一個點，但不准 `..`
WORKTREE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
# Claude Code 的 session id 是 UUID
SESSION_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\Z")
# `claude --bg` 印出的短 id、或我們自己的派工 id
SHORT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
# 子 agent 的對話檔：subagents/agent-<id>.jsonl
SUBAGENT_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}\Z")

# Windows 的命令列上限是 32767 字元；留空間給其他參數
MAX_TASK_CHARS = 24000
MAX_NAME_CHARS = 80

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class Invalid(ValueError):
    """輸入不合規則；訊息會原樣給人看，所以寫中文。"""


def robot(value: object) -> str:
    text = str(value or "").strip()
    if not ROBOT_RE.match(text):
        raise Invalid(f"機器人名字不合規則（只能英數、_、-，最多 64 字）：{text[:40]!r}")
    return text


def ident(value: object, what: str = "id") -> str:
    text = str(value or "").strip()
    if not ID_RE.match(text):
        raise Invalid(f"{what} 不合規則（只能英數、_、-）：{text[:40]!r}")
    return text


def worktree(value: object) -> str:
    text = str(value or "").strip()
    if not WORKTREE_RE.match(text) or ".." in text:
        raise Invalid(f"worktree 名字不合規則：{text[:40]!r}")
    return text


def session_id(value: object) -> str:
    text = str(value or "").strip()
    if not SESSION_RE.match(text):
        raise Invalid(f"session id 不是 UUID：{text[:40]!r}")
    return text.lower()


def short_id(value: object) -> str:
    text = str(value or "").strip()
    if not SHORT_ID_RE.match(text):
        raise Invalid(f"id 不合規則：{text[:40]!r}")
    return text


def key(value: object) -> str:
    """畫面上一隻 agent 的鑰匙：session UUID 或我們的派工 id。"""
    text = str(value or "").strip()
    if SESSION_RE.match(text):
        return text.lower()
    if SHORT_ID_RE.match(text):
        return text
    raise Invalid(f"不認得的 agent：{text[:40]!r}")


def subagent(value: object) -> str:
    text = str(value or "").strip()
    if not SUBAGENT_RE.match(text):
        raise Invalid(f"子 agent id 不合規則：{text[:40]!r}")
    return text


def display_name(value: object) -> str:
    """給 session 的名字（`-n`）或畫面上的別名。"""
    text = _CONTROL.sub("", str(value or "")).replace("\n", " ").replace("\r", " ").strip()
    if not text:
        raise Invalid("名字不能是空的")
    if len(text) > MAX_NAME_CHARS:
        raise Invalid(f"名字太長（最多 {MAX_NAME_CHARS} 字）")
    if text.startswith("-"):
        # 開頭是 - 會被 CLI 當成旗標
        raise Invalid("名字不能用 - 開頭")
    return text


def task_text(value: object) -> str:
    """任務／插話的文字：會變成 argv 的最後一個元素。"""
    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL.sub("", text).strip()
    if not text:
        raise Invalid("任務不能是空的")
    if len(text) > MAX_TASK_CHARS:
        raise Invalid(f"任務太長（{len(text)} 字，最多 {MAX_TASK_CHARS}）；Windows 的命令列塞不下")
    if text.startswith("-"):
        # 開頭是 - 的位置參數會被 CLI 當成旗標（例如有人貼上 "--dangerously-..."）。
        # 前面補一個空白，CLI 就只會把它當成文字。
        text = " " + text
    return text
