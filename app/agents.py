"""讀 `claude agents --json` 的輸出，把狀態字對到畫面上的六種狀態。

2.1.352 實際看到的欄位：pid、cwd、kind（"interactive"…）、startedAt（毫秒）、sessionId、name、status
（看過 "busy"、"idle"）。背景 session 的其他狀態字、短 id 的欄位名稱都**還沒在真的機器上看過**，
所以這裡對照表寫寬一點，認不得的字原樣保留（畫面上顯示「？＋原字」），不猜。
"""

from __future__ import annotations

import json
import re

# 畫面上的狀態（順序＝急的在前）
STATUSES = ("needs_input", "failed", "working", "idle", "completed", "stopped", "starting", "gone", "unknown")

WORDS = {
    "needs_input": "等你",
    "failed": "壞了",
    "working": "在做",
    "idle": "閒著",
    "completed": "做完了",
    "stopped": "停了",
    "starting": "起動中",
    "gone": "不在清單",
    "unknown": "看不懂",
}

_MAP = {
    "working": ("busy", "working", "running", "active", "thinking", "streaming", "inprogress", "executing", "responding", "tooluse", "compacting"),
    "needs_input": ("waiting", "needsinput", "awaitinginput", "awaitingapproval", "waitingforinput", "waitingforapproval",
                    "needspermission", "permission", "blocked", "input", "question", "asking", "prompt"),
    "idle": ("idle", "ready", "paused", "sleeping"),
    "completed": ("completed", "complete", "done", "finished", "success", "succeeded", "exited", "readyforreview", "review"),
    "failed": ("failed", "failure", "error", "errored", "crashed", "dead"),
    "stopped": ("stopped", "killed", "cancelled", "canceled", "interrupted", "aborted", "terminated"),
}
_LOOKUP = {word: status for status, words in _MAP.items() for word in words}


def normalize_status(raw: object) -> str:
    if raw is None:
        return "unknown"
    word = re.sub(r"[^a-z]", "", str(raw).lower())
    return _LOOKUP.get(word, "unknown")


def _short_id(item: dict) -> str:
    for k in ("id", "shortId", "short_id", "jobId", "bgId"):
        v = item.get(k)
        if isinstance(v, (str, int)) and str(v).strip():
            return str(v).strip()
    return ""


def _started(item: dict) -> float | None:
    v = item.get("startedAt")
    if isinstance(v, (int, float)):
        return v / 1000.0 if v > 10_000_000_000 else float(v)
    return None


def parse(stdout: str) -> list[dict]:
    """把 JSON 陣列轉成我們自己的形狀；格式不對就丟 ValueError。"""
    text = (stdout or "").strip()
    if not text:
        return []
    start = text.find("[")
    if start < 0:
        raise ValueError("輸出裡找不到 JSON 陣列")
    data = json.loads(text[start:])
    if not isinstance(data, list):
        raise ValueError("輸出不是 JSON 陣列")
    out = []
    for item in data:
        if not isinstance(item, dict):
            continue
        sid = str(item.get("sessionId") or item.get("session_id") or "").strip().lower()
        raw_status = item.get("status", item.get("state"))
        out.append(
            {
                "session_id": sid,
                "short_id": _short_id(item),
                "name": str(item.get("name") or ""),
                "cwd": str(item.get("cwd") or ""),
                "kind": str(item.get("kind") or ""),
                "pid": item.get("pid"),
                "started_at": _started(item),
                "status_raw": "" if raw_status is None else str(raw_status),
                "status": normalize_status(raw_status),
            }
        )
    return out


def is_alive(status: str) -> bool:
    """CLI 的清單裡還算「開著」的（還有行程在）：直接 --resume 會開出複本。"""
    return status in ("working", "needs_input", "idle", "starting")
