"""讀寫文字一律寫明 UTF-8：擁有者的 Windows 系統編碼是 cp950，靠預設編碼中文會壞。

掃 app/ 與 tools/ 的程式：`open()`（文字模式）、`read_text`、`write_text`、帶 text=True 的 subprocess
都必須帶 `encoding=`。
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = sorted([*ROOT.glob("app/*.py"), *ROOT.glob("tools/*.py"), ROOT / "run.py"])


def _kw(call: ast.Call, name: str) -> bool:
    return any(k.arg == name for k in call.keywords)


def _mode(call: ast.Call) -> str:
    # open(path, mode) 的 mode 是第二個參數；Path.open(mode) 是第一個
    pos = 0 if isinstance(call.func, ast.Attribute) else 1
    if len(call.args) > pos and isinstance(call.args[pos], ast.Constant):
        return str(call.args[pos].value)
    for k in call.keywords:
        if k.arg == "mode" and isinstance(k.value, ast.Constant):
            return str(k.value.value)
    return "r"


def test_text_io_always_names_its_encoding():
    bad = []
    for f in FILES:
        tree = ast.parse(f.read_text(encoding="utf-8"), filename=str(f))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else ""
            where = f"{f.relative_to(ROOT)}:{node.lineno}"
            receiver = fn.value.id if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) else ""
            if name == "open" and receiver in ("os", "webbrowser"):
                continue  # os.open 是檔案描述子、webbrowser.open 是開網頁
            if name == "open" and "b" not in _mode(node) and not _kw(node, "encoding"):
                bad.append(f"{where} open() 沒寫 encoding")
            elif name in ("read_text", "write_text") and not _kw(node, "encoding"):
                bad.append(f"{where} {name}() 沒寫 encoding")
            elif name in ("run", "Popen", "check_output") and (_kw(node, "text") or _kw(node, "universal_newlines")) and not _kw(node, "encoding"):
                bad.append(f"{where} subprocess 文字模式沒寫 encoding")
    assert not bad, "\n".join(bad)


def test_subprocess_never_uses_shell_true():
    bad = []
    for f in FILES:
        tree = ast.parse(f.read_text(encoding="utf-8"), filename=str(f))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                for k in node.keywords:
                    if k.arg == "shell" and not (isinstance(k.value, ast.Constant) and k.value.value is False):
                        bad.append(f"{f.relative_to(ROOT)}:{node.lineno}")
    assert not bad, "shell= 只准寫 False：" + ", ".join(bad)


def test_fake_claude_writes_utf8_even_when_the_system_says_cp950(tmp_path, project):
    """Windows 上 python 寫到檔案預設是 cp950；假的 claude 要跟真的一樣吐 UTF-8，不然名字會變亂碼、認不出來。"""
    import os
    import subprocess
    import sys

    env = dict(os.environ, PYTHONIOENCODING="cp950", PYTHONUTF8="0")
    out = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "fake_claude.py"), "--bg", "--agent", "scout", "-n", "偵察－一號", "看看 calc.py"],
        cwd=str(project), env=env, capture_output=True, check=True,
    )
    assert "偵察－一號" in out.stdout.decode("utf-8")
    listing = subprocess.run([sys.executable, str(ROOT / "tools" / "fake_claude.py"), "agents", "--json", "--all"],
                             cwd=str(project), env=env, capture_output=True, check=True)
    assert "偵察－一號" in listing.stdout.decode("utf-8")
