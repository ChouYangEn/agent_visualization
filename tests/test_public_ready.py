"""這個 repo 是公開的：不准有真的使用者路徑、個人信箱、會跳過權限的設定。"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 範例只准用 C:/Users/me、/home/me 這種虛構的
USER_PATH = re.compile(r"(?:[A-Za-z]:[\\/]+Users[\\/]+|/home/|/Users/)(?!me\b|<)[A-Za-z0-9._-]+", re.IGNORECASE)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
ALLOWED_EMAILS = {"noreply@anthropic.com", "sandbox@example.invalid"}


def _tracked() -> list[Path]:
    out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, encoding="utf-8", check=True)
    files = []
    for line in out.stdout.splitlines():
        p = ROOT / line
        if p.suffix.lower() in (".png", ".jpg", ".ico") or not p.is_file():
            continue
        files.append(p)
    return files


def test_no_real_user_paths_or_emails():
    bad = []
    for p in _tracked():
        if p.name == "test_public_ready.py":
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        for m in USER_PATH.finditer(text):
            bad.append(f"{p.relative_to(ROOT)}: {m.group(0)}")
        for m in EMAIL.finditer(text):
            if m.group(0).lower() not in ALLOWED_EMAILS:
                bad.append(f"{p.relative_to(ROOT)}: {m.group(0)}")
    assert not bad, "\n".join(bad)


def test_no_robot_definition_skips_permissions():
    import sys

    sys.path.insert(0, str(ROOT))
    from app import robots

    found = robots.list_dir(ROOT / "robots", "catalog", None)  # README.md 不算機器人
    assert found
    for r in found:
        assert r.permission_mode == "" and not r.unsafe, r.name


def test_local_config_is_not_tracked():
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "config.toml" in ignore.splitlines() and "var/" in ignore.splitlines()
