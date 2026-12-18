#!/usr/bin/env python3
"""起機器人工作室（agent_visualization 的 web app）。

    python run.py                 # 用 config.toml（沒有就用 config.example.toml），開 http://127.0.0.1:8791
    python run.py --demo          # 用假的 claude＋假的專案，不花任何 token，先玩玩看
    python run.py --demo --reset  # demo 從頭來過
    python run.py --no-browser    # 不要自動開瀏覽器
    （環境變數 AV_DEMO_DIR 可以把 demo 放到別的資料夾，截圖工具用）

第一次跑會在 repo 底下建 .venv 並裝好 requirements.txt（加 --no-venv 就不碰，用目前的 python）。
"""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"


def _venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _in_venv() -> bool:
    return sys.prefix != getattr(sys, "base_prefix", sys.prefix)


def bootstrap(argv: list[str]) -> None:
    """不在 venv 裡 → 建好 .venv、裝套件，再用 venv 的 python 重跑自己。"""
    if _in_venv() or "--no-venv" in argv:
        return
    py = _venv_python()
    if not py.exists():
        print("第一次跑：建 .venv …")
        subprocess.check_call([sys.executable, "-m", "venv", str(VENV)])
    req = (ROOT / "requirements.txt").read_bytes()
    marker = VENV / ".av-requirements"
    digest = hashlib.sha256(req).hexdigest()
    if not marker.exists() or marker.read_text(encoding="utf-8").strip() != digest:
        print("裝套件（requirements.txt）…")
        subprocess.check_call([str(py), "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", str(ROOT / "requirements.txt")])
        marker.write_text(digest, encoding="utf-8")
    try:
        code = subprocess.call([str(py), str(ROOT / "run.py"), *argv])
    except KeyboardInterrupt:
        code = 130  # Ctrl+C 同時送到兩個行程；裡面那個自己會收好
    sys.exit(code)


def main(argv: list[str]) -> int:
    # Windows 的主控台被導到檔案時是 cp950，印中文會壞
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if sys.version_info < (3, 11):
        print("需要 Python 3.11 以上（用到 tomllib）")
        return 1
    bootstrap(argv)

    ap = argparse.ArgumentParser(description="機器人工作室")
    ap.add_argument("--demo", action="store_true", help="用假的 claude 與假的專案（不花 token）")
    ap.add_argument("--reset", action="store_true", help="demo 從頭來過")
    ap.add_argument("--speed", type=float, default=1.0, help="demo 的時間快轉倍數")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--no-venv", action="store_true", help="不建 .venv，用目前的 python")
    args = ap.parse_args(argv)

    sys.path.insert(0, str(ROOT))
    if args.demo:
        from app import demo

        demo_root = Path(os.environ.get("AV_DEMO_DIR") or ROOT / "var" / "demo")
        demo.apply(demo.prepare(demo_root, reset=args.reset, speed=args.speed))

    import uvicorn

    from app import config as config_mod
    from app.server import create_app

    cfg = config_mod.load()
    if args.port:
        cfg.port = args.port
    app = create_app(cfg)
    url = f"http://127.0.0.1:{cfg.port}/"
    print()
    print("  機器人工作室" + ("（demo：假的 claude，不花 token）" if args.demo else ""))
    print(f"  網址      {url}")
    print(f"  設定檔    {cfg.source}")
    print(f"  claude    {cfg.claude_bin or '（PATH 上的 claude）'}")
    print(f"  對話檔    {cfg.claude_home / 'projects'}")
    for w in cfg.warnings:
        print(f"  ⚠ {w}")
    print("  Ctrl+C 結束")
    print()
    if not args.no_browser:
        threading.Thread(target=lambda: (time.sleep(1.2), webbrowser.open(url)), daemon=True).start()
    # 只綁本機；沒有任何選項可以改成 0.0.0.0
    try:
        uvicorn.run(app, host="127.0.0.1", port=cfg.port, log_level="warning")
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
