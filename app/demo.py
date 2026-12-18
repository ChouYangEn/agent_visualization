"""`python run.py --demo`：用假的 claude 跟假的專案起一套，不花任何 token。

全部放在 `var/demo/`（不進版控）：
- `projects/sandbox-app/`：trial/sandbox-seed 的內容＋三隻機器人（匯報員故意留在倉庫，示範「複製到專案」）
- `claude-home/`：假的 `~/.claude`（`CLAUDE_CONFIG_DIR` 指過來；假的 claude 把對話檔寫在這裡）
- `home/`：這個 app 的狀態
- `config.toml`：指向上面這些路徑的設定
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from .config import REPO_ROOT

DEMO_ROBOTS = ("scout", "builder", "reviewer")


def _toml_str(p: Path) -> str:
    return '"' + str(p).replace("\\", "/").replace('"', '\\"') + '"'


def prepare(root: Path, reset: bool = False, speed: float = 1.0) -> dict[str, str]:
    """建好 demo 的資料夾，回傳要設的環境變數。"""
    if reset and root.exists():
        shutil.rmtree(root)
    project = root / "projects" / "sandbox-app"
    claude_home = root / "claude-home"
    home = root / "home"
    if not project.exists():
        project.mkdir(parents=True)
        seed = REPO_ROOT / "trial" / "sandbox-seed"
        for f in seed.iterdir():
            if f.is_file():
                shutil.copyfile(f, project / f.name)
        agents = project / ".claude" / "agents"
        agents.mkdir(parents=True)
        for name in DEMO_ROBOTS:
            src = REPO_ROOT / "robots" / f"{name}.md"
            if src.exists():
                shutil.copyfile(src, agents / src.name)
    claude_home.mkdir(parents=True, exist_ok=True)
    home.mkdir(parents=True, exist_ok=True)
    cfg = root / "config.toml"
    cfg.write_text(
        "\n".join(
            [
                "# 由 python run.py --demo 產生；每次起動都會重寫",
                "[server]",
                "port = 8791",
                "",
                "[claude]",
                "poll_seconds = 2",
                "idle_poll_seconds = 15",
                "",
                "[[projects]]",
                'id = "sandbox"',
                'name = "沙盒專案（demo）"',
                f"path = {_toml_str(project)}",
                "",
                "[[desks]]",
                'id = "main"',
                'name = "主桌"',
                'project = "sandbox"',
                'note = "只讀的機器人在這裡看專案"',
                "",
                "[[desks]]",
                'id = "fix-bug"',
                'name = "修 bug 桌"',
                'project = "sandbox"',
                'worktree = "fix-bug"',
                'note = "工人在自己的 worktree 改程式；審查員也來這裡看"',
                "",
                "[[desks]]",
                'id = "docs"',
                'name = "文件桌"',
                'project = "sandbox"',
                'worktree = "docs"',
                "",
                "[[teams]]",
                'id = "fix-flow"',
                'name = "修 bug 小隊"',
                'note = "偵察 → 工人 → 審查 → 匯報；每一棒都要你按開工"',
                "steps = [",
                '  { robot = "scout", desk = "main" },',
                '  { robot = "builder", desk = "fix-bug" },',
                '  { robot = "reviewer", desk = "fix-bug" },',
                '  { robot = "reporter", desk = "main" },',
                "]",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return {
        "AV_CONFIG": str(cfg),
        "AV_HOME": str(home),
        "CLAUDE_CONFIG_DIR": str(claude_home),
        "CLAUDE_BIN": str(REPO_ROOT / "tools" / "fake_claude.py"),
        "FAKE_CLAUDE_SEED": "1",
        "FAKE_CLAUDE_SPEED": str(speed),
    }


def apply(env: dict[str, str]) -> None:
    os.environ.update(env)
