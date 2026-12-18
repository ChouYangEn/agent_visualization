"""讀 Claude Code 的對話檔（`<claude home>/projects/<cwd slug>/<sessionId>.jsonl`）。

兩種讀法：
- `Summarizer`：給地板上的卡片用，**增量**讀（記住讀到哪個位元組），只算花費、最後一句話、現在在用哪個工具。
- `conversation()`：點開抽屜才讀整份，轉成人看得懂的項目。

格式重點（2.1.352 實際看到的）：
- 每行一個 JSON，`type` 是 user／assistant／system／attachment／…，我們只看 user 與 assistant。
- 一則 assistant 訊息的每個內容區塊（thinking、text、tool_use）各佔一行，**共用同一個 `message.id`
  與同一份 `usage`** → 算 token 一定要用 `message.id` 去重。
- `cost-state` 行帶 CLI 自己算的 `totalCostUSD`（同一個行程累加；行程重開 `startTime` 會變）。
- 子 agent：`<sessionId>/subagents/agent-<id>.jsonl`＋`.meta.json`（description、agentType、model、toolUseId）。
"""

from __future__ import annotations

import datetime as dt
import json
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path

from .pricing import PriceTable

TOOL_RESULT_LIMIT = 1500
TOOL_INPUT_LIMIT = 2000
TEXT_LIMIT = 20000


# ---------------------------------------------------------------- 路徑

def slug(cwd: str) -> str:
    """cwd → `projects/` 底下的資料夾名。

    Claude Code 把路徑裡每一個不是英數的字換成 `-`（JavaScript 的 `replace(/[^a-zA-Z0-9]/g, "-")`）。
    JavaScript 是一個 UTF-16 單位換一個，所以 BMP 以外的字（例如某些 emoji）會變成兩個 `-`。
    例：`/home/me/sandbox-app` → `-home-me-sandbox-app`；`C:\\work\\sandbox-app` → `C--work-sandbox-app`。
    很長的路徑 Claude Code 可能會截斷加雜湊——算不中就退回去掃整個 projects/（`find_transcript`）。
    """
    out = []
    for ch in cwd:
        if ch.isascii() and ch.isalnum():
            out.append(ch)
        elif ord(ch) > 0xFFFF:
            out.append("--")
        else:
            out.append("-")
    return "".join(out)


_scan_cache: dict[tuple[str, str], Path] = {}
_scan_lock = threading.Lock()


def find_transcript(claude_home: Path, session_id: str, cwd: str | None = None) -> Path | None:
    projects = claude_home / "projects"
    name = f"{session_id}.jsonl"
    if cwd:
        p = projects / slug(cwd) / name
        if p.is_file():
            return p
    key = (str(claude_home), session_id)
    with _scan_lock:
        hit = _scan_cache.get(key)
    if hit and hit.is_file():
        return hit
    if not projects.is_dir():
        return None
    try:
        for d in projects.iterdir():
            p = d / name
            if p.is_file():
                with _scan_lock:
                    _scan_cache[key] = p
                return p
    except OSError:
        return None
    return None


def subagent_files(main: Path) -> list[dict]:
    """主對話檔旁邊的子 agent：[{id, path, meta}]，照檔案時間排。"""
    d = main.with_suffix("") / "subagents"
    if not d.is_dir():
        return []
    out = []
    for p in d.glob("agent-*.jsonl"):
        aid = p.stem[len("agent-"):]
        meta: dict = {}
        mp = p.with_name(p.stem + ".meta.json")
        if mp.is_file():
            try:
                meta = json.loads(mp.read_text(encoding="utf-8", errors="replace"))
            except (OSError, ValueError):
                meta = {}
        try:
            mtime = p.stat().st_mtime
        except OSError:
            mtime = 0.0
        out.append({"id": aid, "path": p, "meta": meta if isinstance(meta, dict) else {}, "mtime": mtime})
    out.sort(key=lambda x: x["mtime"])
    return out


# ---------------------------------------------------------------- 小工具

def _ts(value: object) -> float | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return dt.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _one_line(text: str, limit: int) -> str:
    t = " ".join(str(text).split())
    return t if len(t) <= limit else t[: limit - 1] + "…"


def tool_brief(name: str, inp: object) -> str:
    """工具呼叫的一行摘要：Bash 給指令、Read 給檔名…"""
    if not isinstance(inp, dict):
        return ""
    for k in ("command", "file_path", "path", "pattern", "url", "query", "description", "skill", "prompt", "notebook_path"):
        v = inp.get(k)
        if isinstance(v, str) and v.strip():
            return _one_line(v, 120)
    try:
        return _one_line(json.dumps(inp, ensure_ascii=False), 120)
    except (TypeError, ValueError):
        return ""


def _result_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for b in content:
            if isinstance(b, dict):
                if b.get("type") == "text":
                    parts.append(str(b.get("text", "")))
                elif b.get("type") == "image":
                    parts.append("[圖片]")
                else:
                    parts.append(f"[{b.get('type', '?')}]")
            else:
                parts.append(str(b))
        return "\n".join(parts)
    if content is None:
        return ""
    return str(content)


def _clip(text: str, limit: int) -> tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    return text[:limit] + f"\n…（後面還有 {len(text) - limit} 字）", True


# ---------------------------------------------------------------- 卡片用的摘要（增量）

@dataclass
class Totals:
    input: int = 0
    output: int = 0
    cache_read: int = 0
    cache_write: int = 0
    usd: float = 0.0
    unpriced: int = 0  # 認不得 model、沒算進 usd 的訊息數

    def add_usage(self, usage: dict, usd: float | None) -> None:
        self.input += _int(usage.get("input_tokens"))
        self.output += _int(usage.get("output_tokens"))
        self.cache_read += _int(usage.get("cache_read_input_tokens"))
        self.cache_write += _int(usage.get("cache_creation_input_tokens"))
        if usd is None:
            self.unpriced += 1
        else:
            self.usd += usd

    def merge(self, other: "Totals") -> None:
        self.input += other.input
        self.output += other.output
        self.cache_read += other.cache_read
        self.cache_write += other.cache_write
        self.usd += other.usd
        self.unpriced += other.unpriced

    def as_dict(self) -> dict:
        return {
            "input": self.input,
            "output": self.output,
            "cache_read": self.cache_read,
            "cache_write": self.cache_write,
            "usd": round(self.usd, 6),
            "unpriced": self.unpriced,
        }


@dataclass
class Summary:
    totals: Totals = field(default_factory=Totals)
    by_day: dict[str, Totals] = field(default_factory=dict)
    models: dict[str, int] = field(default_factory=dict)
    first_user_text: str = ""
    last_text: str = ""  # 最後一段 assistant 文字（交棒時當「回報」）
    last_activity: dict = field(default_factory=dict)  # {"kind": "text"|"tool"|"user", ...}
    pending_tools: dict[str, dict] = field(default_factory=dict)  # tool_use_id → {name, brief}
    context_tokens: int = 0  # 最近一次呼叫的輸入（＝現在的脈絡有多大）
    last_ts: float | None = None
    assistant_messages: int = 0
    tool_calls: int = 0
    cli_cost: dict[str, float] = field(default_factory=dict)  # startTime → totalCostUSD
    last_stop_reason: str = ""

    def cli_cost_usd(self) -> float | None:
        if not self.cli_cost:
            return None
        return round(sum(self.cli_cost.values()), 6)

    def current_tool(self) -> dict | None:
        if not self.pending_tools:
            return None
        # 最後一個還沒有結果的
        name, info = list(self.pending_tools.items())[-1]
        return info


class _FileState:
    def __init__(self) -> None:
        self.offset = 0
        self.size = 0
        self.mtime = 0.0
        self.seen_msgs: set[str] = set()
        self.summary = Summary()


class Summarizer:
    """記住每個檔讀到哪裡，下次只讀新加的行。執行緒安全。"""

    def __init__(self, prices: PriceTable) -> None:
        self.prices = prices
        self._files: dict[str, _FileState] = {}
        self._lock = threading.Lock()

    def summarize(self, path: Path) -> Summary:
        key = str(path)
        with self._lock:
            st = self._files.get(key)
            if st is None:
                st = self._files[key] = _FileState()
            try:
                stat = path.stat()
            except OSError:
                return st.summary
            if stat.st_size < st.offset:  # 檔案被截短或換掉 → 重讀
                st = self._files[key] = _FileState()
            if stat.st_size == st.offset:
                return st.summary
            with open(path, "rb") as f:
                f.seek(st.offset)
                chunk = f.read()
            end = chunk.rfind(b"\n")
            if end < 0:
                return st.summary  # 還沒寫完一整行
            for raw in chunk[: end + 1].splitlines():
                if raw.strip():
                    self._feed(st, raw)
            st.offset += end + 1
            st.size = stat.st_size
            st.mtime = stat.st_mtime
            return st.summary

    def forget(self, path: Path) -> None:
        with self._lock:
            self._files.pop(str(path), None)

    def _feed(self, st: _FileState, raw: bytes) -> None:
        try:
            obj = json.loads(raw.decode("utf-8", errors="replace"))
        except ValueError:
            return
        if not isinstance(obj, dict):
            return
        s = st.summary
        typ = obj.get("type")
        ts = _ts(obj.get("timestamp"))
        if typ == "cost-state":
            start = str(obj.get("startTime", ""))
            try:
                s.cli_cost[start] = float(obj.get("totalCostUSD") or 0.0)
            except (TypeError, ValueError):
                pass
            return
        if typ not in ("user", "assistant"):
            return
        if obj.get("isSidechain") and not obj.get("agentId"):
            return  # 舊格式：子 agent 的行混在主檔裡
        msg = obj.get("message")
        if not isinstance(msg, dict):
            return
        if ts:
            s.last_ts = ts
        content = msg.get("content")
        if typ == "assistant":
            mid = str(msg.get("id") or obj.get("uuid") or "")
            usage = msg.get("usage")
            model = str(msg.get("model") or "")
            if mid and mid not in st.seen_msgs and isinstance(usage, dict):
                st.seen_msgs.add(mid)
                # "<synthetic>" 是 CLI 自己補的訊息（例如錯誤），不花錢
                usd = 0.0 if model == "<synthetic>" else self.prices.cost(model, usage)
                s.totals.add_usage(usage, usd)
                day = dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d") if ts else "unknown"
                s.by_day.setdefault(day, Totals()).add_usage(usage, usd)
                if model and model != "<synthetic>":
                    s.models[model] = s.models.get(model, 0) + 1
                s.assistant_messages += 1
                s.context_tokens = (
                    _int(usage.get("input_tokens"))
                    + _int(usage.get("cache_read_input_tokens"))
                    + _int(usage.get("cache_creation_input_tokens"))
                )
            if msg.get("stop_reason"):
                s.last_stop_reason = str(msg.get("stop_reason"))
            if isinstance(content, list):
                for b in content:
                    if not isinstance(b, dict):
                        continue
                    bt = b.get("type")
                    if bt == "text" and str(b.get("text", "")).strip():
                        s.last_text = str(b.get("text", ""))[:TEXT_LIMIT]
                        s.last_activity = {"kind": "text", "text": _one_line(s.last_text, 200)}
                    elif bt == "tool_use":
                        name = str(b.get("name") or "?")
                        info = {"name": name, "brief": tool_brief(name, b.get("input"))}
                        s.pending_tools[str(b.get("id") or len(s.pending_tools))] = info
                        s.last_activity = {"kind": "tool", **info}
                        s.tool_calls += 1
            elif isinstance(content, str) and content.strip():
                s.last_text = content[:TEXT_LIMIT]
                s.last_activity = {"kind": "text", "text": _one_line(content, 200)}
        else:  # user
            if obj.get("isMeta"):
                return
            texts = []
            if isinstance(content, list):
                for b in content:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_result":
                        s.pending_tools.pop(str(b.get("tool_use_id") or ""), None)
                    elif b.get("type") == "text":
                        texts.append(str(b.get("text", "")))
            elif isinstance(content, str):
                texts.append(content)
            text = "\n".join(t for t in texts if t.strip())
            if text.strip():
                if not s.first_user_text:
                    s.first_user_text = text[:TEXT_LIMIT]
                s.last_activity = {"kind": "user", "text": _one_line(text, 200)}


def _int(v: object) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


# ---------------------------------------------------------------- 抽屜用的完整對話

def conversation(path: Path, limit: int = 300, subagents: list[dict] | None = None) -> dict:
    """整份對話 → 給人看的項目清單（最多 `limit` 項，取最後的）。

    項目：
      {"kind": "user", "text", "ts"}
      {"kind": "assistant", "text", "ts", "model"}
      {"kind": "thinking", "text", "ts"}
      {"kind": "tool", "id", "name", "brief", "input", "result", "is_error", "ts", "subagent"}
    """
    sub_by_tool = {}
    for sa in subagents or []:
        tid = sa.get("meta", {}).get("toolUseId")
        if tid:
            sub_by_tool[str(tid)] = sa["id"]
    items: list[dict] = []
    tools: dict[str, dict] = {}
    try:
        f = open(path, "r", encoding="utf-8", errors="replace")
    except OSError as e:
        return {"items": [], "omitted": 0, "error": f"讀不到對話檔：{e}"}
    with f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if not isinstance(obj, dict):
                continue
            typ = obj.get("type")
            if typ not in ("user", "assistant"):
                continue
            if obj.get("isSidechain") and not obj.get("agentId"):
                continue
            if obj.get("isMeta"):
                continue
            msg = obj.get("message")
            if not isinstance(msg, dict):
                continue
            ts = _ts(obj.get("timestamp"))
            content = msg.get("content")
            if typ == "assistant":
                model = str(msg.get("model") or "")
                blocks = content if isinstance(content, list) else [{"type": "text", "text": str(content or "")}]
                for b in blocks:
                    if not isinstance(b, dict):
                        continue
                    bt = b.get("type")
                    if bt == "text":
                        text = str(b.get("text", ""))
                        if text.strip():
                            items.append({"kind": "assistant", "text": _clip(text, TEXT_LIMIT)[0], "ts": ts, "model": model})
                    elif bt in ("thinking", "redacted_thinking"):
                        items.append({"kind": "thinking", "text": _clip(str(b.get("thinking", "")), 4000)[0], "ts": ts})
                    elif bt == "tool_use":
                        tid = str(b.get("id") or "")
                        name = str(b.get("name") or "?")
                        try:
                            inp = json.dumps(b.get("input"), ensure_ascii=False, indent=2)
                        except (TypeError, ValueError):
                            inp = str(b.get("input"))
                        item = {
                            "kind": "tool",
                            "id": tid,
                            "name": name,
                            "brief": tool_brief(name, b.get("input")),
                            "input": _clip(inp, TOOL_INPUT_LIMIT)[0],
                            "result": None,
                            "is_error": False,
                            "ts": ts,
                            "subagent": sub_by_tool.get(tid),
                        }
                        items.append(item)
                        if tid:
                            tools[tid] = item
            else:
                texts = []
                if isinstance(content, list):
                    for b in content:
                        if not isinstance(b, dict):
                            continue
                        if b.get("type") == "tool_result":
                            tid = str(b.get("tool_use_id") or "")
                            target = tools.get(tid)
                            text = _result_text(b.get("content"))
                            if target is not None:
                                target["result"] = _clip(text, TOOL_RESULT_LIMIT)[0]
                                target["is_error"] = bool(b.get("is_error"))
                        elif b.get("type") == "text":
                            texts.append(str(b.get("text", "")))
                        elif b.get("type") == "image":
                            texts.append("[圖片]")
                elif isinstance(content, str):
                    texts.append(content)
                text = "\n".join(t for t in texts if t.strip())
                if text.strip():
                    items.append({"kind": "user", "text": _clip(text, TEXT_LIMIT)[0], "ts": ts})
    omitted = max(0, len(items) - limit)
    return {"items": items[omitted:], "omitted": omitted, "error": ""}


def today() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d")


def file_age(path: Path) -> float | None:
    try:
        return max(0.0, dt.datetime.now().timestamp() - os.path.getmtime(path))
    except OSError:
        return None
