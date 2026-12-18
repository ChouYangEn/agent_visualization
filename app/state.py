"""這個 app 自己記的東西（`var/state.json`）：從這裡派出去的工、別名。

Claude Code 已經記的（session、對話、狀態）不重複記；這裡只記 CLI 沒有的：
這一隻是哪個機器人、在哪張桌子、原本的任務、屬於哪個團隊第幾棒、從誰手上接棒。
刪掉這個檔不會壞任何東西，只是畫面上少了這些標籤。
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

VERSION = 1


class State:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        self._data = self._load()

    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("aliases", {})
                data.setdefault("dispatches", {})
                data.setdefault("hidden", [])
                return data
        except (OSError, ValueError):
            pass
        return {"version": VERSION, "aliases": {}, "dispatches": {}, "hidden": []}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    # ---- 讀
    def snapshot(self) -> dict:
        with self._lock:
            return json.loads(json.dumps(self._data))

    def dispatches(self) -> dict[str, dict]:
        with self._lock:
            return {k: dict(v) for k, v in self._data["dispatches"].items()}

    def dispatch(self, key: str) -> dict | None:
        with self._lock:
            d = self._data["dispatches"].get(key)
            return dict(d) if d else None

    def alias(self, key: str) -> str | None:
        with self._lock:
            return self._data["aliases"].get(key)

    def aliases(self) -> dict[str, str]:
        with self._lock:
            return dict(self._data["aliases"])

    def hidden(self) -> set[str]:
        with self._lock:
            return set(self._data["hidden"])

    # ---- 寫
    def add_dispatch(self, record: dict) -> None:
        with self._lock:
            record.setdefault("created_at", time.time())
            self._data["dispatches"][record["key"]] = record
            self._save()

    def update_dispatch(self, key: str, **changes) -> None:
        with self._lock:
            d = self._data["dispatches"].get(key)
            if d is None:
                return
            d.update(changes)
            self._save()

    def set_alias(self, key: str, name: str | None) -> None:
        with self._lock:
            if name:
                self._data["aliases"][key] = name
            else:
                self._data["aliases"].pop(key, None)
            self._save()

    def hide(self, key: str) -> None:
        with self._lock:
            if key not in self._data["hidden"]:
                self._data["hidden"].append(key)
                self._save()
