#!/usr/bin/env python3
"""拍 docs/screenshots/ 的截圖：起一套 demo（假的 claude），照劇本派工、交棒，再用 Playwright 拍。

    pip install playwright   # 版本要跟裝好的瀏覽器對得上；沒有瀏覽器就 `playwright install chromium`
    python tools/screenshots.py

不花任何 token：全部用 tools/fake_claude.py。demo 放在暫存資料夾，port 8795。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "screenshots"
PORT = 8795
BASE = f"http://127.0.0.1:{PORT}"
SPEED = 2.0


class Api:
    def __init__(self) -> None:
        html = urllib.request.urlopen(BASE + "/").read().decode("utf-8")
        self.token = re.search(r'name="av-token" content="([^"]+)"', html).group(1)

    def call(self, path: str, body: dict | None = None) -> dict:
        req = urllib.request.Request(BASE + path, method="POST" if body is not None else "GET")
        req.add_header("X-AV-Token", self.token)
        data = None
        if body is not None:
            req.add_header("Content-Type", "application/json")
            data = json.dumps(body).encode("utf-8")
        with urllib.request.urlopen(req, data=data) as r:
            return json.loads(r.read().decode("utf-8"))

    def floor(self) -> dict:
        return self.call("/api/refresh", {})

    def wait(self, key: str, statuses: tuple[str, ...], timeout: float = 60) -> dict:
        deadline = time.time() + timeout
        while time.time() < deadline:
            c = self.floor()["cards"].get(key)
            if c and c["status"] in statuses:
                return c
            time.sleep(0.5)
        raise TimeoutError(f"{key} 沒有變成 {statuses}")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    demo_dir = Path(tempfile.mkdtemp(prefix="av-shots-"))
    env = dict(os.environ, AV_DEMO_DIR=str(demo_dir), PYTHONUTF8="1")
    server = subprocess.Popen(
        [sys.executable, str(ROOT / "run.py"), "--demo", "--reset", "--no-browser", "--no-venv", "--port", str(PORT), "--speed", str(SPEED)],
        cwd=str(ROOT), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(BASE + "/")
                break
            except OSError:
                time.sleep(0.25)
        api = Api()
        # 第一棒：偵察（團隊第 1 棒）
        a = api.call("/api/dispatch", {"robot": "scout", "desk": "main", "name": "偵察-bug", "team": "fix-flow", "step": 0,
                                       "task": "跑 python -m unittest 會失敗的那兩支，各是哪一行造成的？"})["key"]
        time.sleep(1)
        api.call("/api/dispatch", {"robot": "reviewer", "desk": "docs", "name": "審查-舊分支",
                                   "task": "審查 docs 這個 worktree 上禮拜的改動。[fail]"})
        api.wait(a, ("completed",))
        draft = api.call(f"/api/agents/{a}/handoff", {})
        b = api.call("/api/dispatch", {**draft, "name": "工人-修bug"})["key"]
        time.sleep(0.4)
        api.call("/api/dispatch", {"robot": "scout", "desk": "main", "name": "偵察-文件",
                                   "task": "README 寫的行為跟 calc.py 實際的行為，有哪裡對不上？"})
        lobby = api.floor()["lobby"]
        if lobby:
            api.call(f"/api/agents/{lobby[0]}/rename", {"name": "我的終端機"})
        api.wait(b, ("needs_input",))

        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2, color_scheme="dark")
            page = ctx.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(BASE + "/")
            page.wait_for_selector(".seat.st-needs_input", timeout=15000)
            page.wait_for_timeout(600)
            # 左欄是 sticky（高度＝視窗），整頁截圖時把視窗拉高，左欄才不會被切掉
            page.set_viewport_size({"width": 1440, "height": 1900})
            page.wait_for_timeout(300)
            page.screenshot(path=str(OUT / "01-floor.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 900})

            # 對話抽屜：點偵察-bug，展開一個工具呼叫
            page.locator(f'.seat[data-key="{a}"]').click()
            page.wait_for_selector("#drawer-body details.tool")
            page.locator("#drawer-body details.tool").nth(2).evaluate("el => el.open = true")
            page.wait_for_timeout(500)
            page.screenshot(path=str(OUT / "03-conversation.png"))
            page.locator("#drawer-close").click()
            page.wait_for_timeout(400)

            # 拖機器人到桌上 → 派工對話框（含 argv 預覽）
            page.locator('#shelf-list .robot[data-robot="scout"]').drag_to(page.locator('.desk[data-desk="docs"] .tabletop'))
            page.wait_for_selector("#dispatch-dialog[open]")
            page.fill("#d-name", "偵察-測試")
            page.fill("#d-task", "test_calc.py 裡還缺哪些邊界情況的測試？列出來就好，不要寫程式。")
            page.wait_for_selector("#d-problems li.good", timeout=10000)
            page.wait_for_timeout(400)
            page.screenshot(path=str(OUT / "02-dispatch.png"))
            page.locator('#dispatch-form button[value="cancel"]').last.click()

            # 交棒：工人做完 → 交棒 → 審查員
            api.wait(b, ("completed",))
            page.wait_for_selector(f'.seat[data-key="{b}"].st-completed')
            page.locator(f'.seat[data-key="{b}"] [data-act="handoff"]').click()
            page.wait_for_selector("#dispatch-dialog[open]")
            page.wait_for_selector("#d-problems li.good", timeout=10000)
            page.wait_for_timeout(400)
            page.screenshot(path=str(OUT / "04-handoff.png"))
            page.locator('#dispatch-form button[value="cancel"]').last.click()

            # 亮色
            page.locator("#btn-theme").click()
            page.set_viewport_size({"width": 1440, "height": 1900})
            page.wait_for_timeout(500)
            page.screenshot(path=str(OUT / "05-floor-light.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 900})

            # 新機器人
            page.locator("#btn-new-robot").click()
            page.wait_for_selector("#robot-edit:not([hidden])")
            page.fill("#r-name", "tester")
            page.fill("#r-desc", "測試員。只補測試，不改程式；跑過才回報。")
            page.wait_for_timeout(300)
            page.screenshot(path=str(OUT / "06-robot-editor.png"))
            browser.close()
            if errors:
                print("頁面錯誤：", *errors, sep="\n  ")
                return 1
        print("截圖存在", OUT)
        return 0
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    sys.exit(main())
