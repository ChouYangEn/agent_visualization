"""共用的 fixture。

**測試不准碰真的 claude、真的 ~/.claude**：
- autouse 的 `_isolate` 把 CLAUDE_CONFIG_DIR、CLAUDE_BIN、AV_HOME、AV_CONFIG 全部指到 tmp 與假的 claude。
- 假的 claude（tools/fake_claude.py）沒有 CLAUDE_CONFIG_DIR 就拒絕執行。
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config as config_mod  # noqa: E402
from app.config import Config, Desk, Project, Team, TeamStep  # noqa: E402
from app.pricing import PriceTable  # noqa: E402

FAKE = ROOT / "tools" / "fake_claude.py"
TOKEN = "test-token-123"
BASE_URL = "http://127.0.0.1:8791"


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    claude_home = tmp_path / "claude-home"
    claude_home.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_home))
    monkeypatch.setenv("CLAUDE_BIN", str(FAKE))
    monkeypatch.setenv("AV_HOME", str(tmp_path / "av-home"))
    monkeypatch.setenv("AV_CONFIG", str(tmp_path / "no-such-config.toml"))
    monkeypatch.setenv("FAKE_CLAUDE_SPEED", "1000")
    monkeypatch.delenv("FAKE_CLAUDE_SEED", raising=False)
    yield


@pytest.fixture
def claude_home(tmp_path) -> Path:
    return tmp_path / "claude-home"


@pytest.fixture
def project(tmp_path) -> Path:
    """一個假的專案：沙盒內容＋三隻機器人（匯報員留在倉庫）。"""
    p = tmp_path / "work" / "sandbox-app"
    p.mkdir(parents=True)
    for f in (ROOT / "trial" / "sandbox-seed").iterdir():
        if f.is_file():
            shutil.copyfile(f, p / f.name)
    agents = p / ".claude" / "agents"
    agents.mkdir(parents=True)
    for name in ("scout", "builder", "reviewer"):
        shutil.copyfile(ROOT / "robots" / f"{name}.md", agents / f"{name}.md")
    return p


@pytest.fixture
def cfg(tmp_path, project, claude_home) -> Config:
    c = Config(source=None)
    c.port = 8791
    c.claude_bin = str(FAKE)
    c.poll_seconds = 1
    c.home = tmp_path / "av-home"
    c.claude_home = claude_home
    c.catalog_dir = ROOT / "robots"
    c.projects = {"sandbox": Project(id="sandbox", name="沙盒", path=project)}
    c.desks = {
        "main": Desk(id="main", name="主桌", project="sandbox"),
        "fix-bug": Desk(id="fix-bug", name="修 bug 桌", project="sandbox", worktree="fix-bug"),
    }
    c.teams = {
        "fix-flow": Team(
            id="fix-flow",
            name="修 bug 小隊",
            steps=[
                TeamStep("scout", "main"),
                TeamStep("builder", "fix-bug"),
                TeamStep("reviewer", "fix-bug"),
                TeamStep("reporter", "main"),
            ],
        )
    }
    c.prices = PriceTable()
    return c


@pytest.fixture
def client(cfg):
    from fastapi.testclient import TestClient

    from app.server import create_app

    app = create_app(cfg, token=TOKEN, start_poller=False)
    with TestClient(app, base_url=BASE_URL) as c:
        c.headers.update({"X-AV-Token": TOKEN})
        c.app_state = app.state
        yield c


def write_jsonl(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return path


def fake_calls(claude_home: Path) -> list[dict]:
    p = claude_home / "fake-claude" / "calls.jsonl"
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


__all__ = ["config_mod", "write_jsonl", "fake_calls", "TOKEN", "BASE_URL", "FAKE", "ROOT"]
