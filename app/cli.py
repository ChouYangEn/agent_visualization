"""唯一會呼叫 `claude` 的地方。

- argv 一律是固定形狀的 list，`shell=False`，從不 join 成字串。
- 每一個 argv 在執行前都過 `assert_safe()`：永遠不准出現跳過權限的旗標。
- 權限模式只給三種：預設（不帶旗標）、`acceptEdits`、`plan`，而且是人在派工那一下選的。
- 輸出寫到暫存檔再讀（不用 pipe）：`claude --bg` 生出來的背景行程如果繼承了 pipe，
  `communicate()` 會等到它結束才回來；寫檔就只等 `claude` 本身結束。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path

# 這些旗標或值在 argv 裡出現任何一次就拒絕執行
FORBIDDEN_FLAGS = (
    "--dangerously-skip-permissions",
    "--allow-dangerously-skip-permissions",
)
FORBIDDEN_VALUES = ("bypassPermissions", "dontAsk")
# 人在派工時能選的權限模式；"default" 表示不帶 --permission-mode
PERMISSION_MODES = ("default", "acceptEdits", "plan")
_FLAG_MODES = ("acceptEdits", "plan")


class UnsafeArgv(RuntimeError):
    pass


class ClaudeMissing(RuntimeError):
    pass


def assert_safe(argv: list[str]) -> None:
    if not isinstance(argv, list) or not all(isinstance(a, str) for a in argv):
        raise UnsafeArgv("argv 必須是字串的 list")
    for i, a in enumerate(argv):
        low = a.strip()
        for flag in FORBIDDEN_FLAGS:
            if low == flag or low.startswith(flag + "="):
                raise UnsafeArgv(f"拒絕執行：argv 裡有 {flag}")
        if low.startswith("--dangerously"):
            raise UnsafeArgv("拒絕執行：argv 裡有 --dangerously-*")
        if low in FORBIDDEN_VALUES:
            raise UnsafeArgv(f"拒絕執行：argv 裡有 {low}")
        if low == "--permission-mode":
            value = argv[i + 1] if i + 1 < len(argv) else ""
            if value not in _FLAG_MODES:
                raise UnsafeArgv(f"拒絕執行：權限模式只能是 {', '.join(_FLAG_MODES)}，收到 {value!r}")
        if low.startswith("--permission-mode="):
            value = low.split("=", 1)[1]
            if value not in _FLAG_MODES:
                raise UnsafeArgv(f"拒絕執行：權限模式只能是 {', '.join(_FLAG_MODES)}，收到 {value!r}")


# ---------------------------------------------------------------- argv 的形狀

def dispatch_argv(
    base: list[str],
    *,
    robot: str,
    name: str,
    task: str,
    worktree: str | None = None,
    session_id: str | None = None,
    permission_mode: str = "default",
) -> list[str]:
    """`claude --bg --agent <robot> -n <name> [--session-id U] [-w WT] [--permission-mode M] <task>`"""
    if permission_mode not in PERMISSION_MODES:
        raise UnsafeArgv(f"權限模式只能是 {', '.join(PERMISSION_MODES)}")
    argv = list(base) + ["--bg", "--agent", robot, "-n", name]
    if session_id:
        argv += ["--session-id", session_id]
    if worktree:
        argv += ["-w", worktree]
    if permission_mode in _FLAG_MODES:
        argv += ["--permission-mode", permission_mode]
    argv.append(task)
    assert_safe(argv)
    return argv


def talk_argv(base: list[str], *, session_id: str, message: str) -> list[str]:
    """接著同一個 session 說話：`claude --bg --resume <session-id> <msg>`。

    官方 `--help`：「With --resume <session-id>, continues that session in the background under the
    same ID, or starts a copy and says so when the session is already running」。
    所以還開著的 session 要先 stop 再 resume，不然會多出一個複本。
    """
    argv = list(base) + ["--bg", "--resume", session_id, message]
    assert_safe(argv)
    return argv


def stop_argv(base: list[str], ident: str) -> list[str]:
    argv = list(base) + ["stop", ident]
    assert_safe(argv)
    return argv


def rm_argv(base: list[str], ident: str) -> list[str]:
    argv = list(base) + ["rm", ident]
    assert_safe(argv)
    return argv


def logs_argv(base: list[str], ident: str) -> list[str]:
    argv = list(base) + ["logs", ident]
    assert_safe(argv)
    return argv


def agents_argv(base: list[str], include_completed: bool = True) -> list[str]:
    argv = list(base) + ["agents", "--json"]
    if include_completed:
        argv.append("--all")
    assert_safe(argv)
    return argv


# ---------------------------------------------------------------- 找 claude

def base_command(claude_bin: str = "") -> list[str]:
    """回傳 argv 的開頭（通常就是 [claude 的完整路徑]）。

    - 空字串 → 在 PATH 找 `claude`
    - `.py` 結尾 → [目前的 python, 那支檔]（假的 claude 用）
    - Windows 上找到的是 `.cmd`／`.bat` → 拒絕：批次檔會讓 cmd.exe 再解析一次參數，
      任務文字（尤其是交棒時貼進來的、別的 agent 寫的回報）裡的 `&`、`|` 可能被當成指令。
    """
    raw = (claude_bin or "").strip()
    if raw.lower().endswith(".py"):
        p = Path(raw).expanduser()
        if not p.exists():
            raise ClaudeMissing(f"找不到 {p}")
        return [sys.executable, str(p.resolve())]
    found = shutil.which(raw or "claude")
    if not found:
        raise ClaudeMissing(
            "找不到 claude。先裝 Claude Code（官方原生版），或在 config.toml 的 [claude] bin 寫完整路徑。"
        )
    if os.name == "nt" and Path(found).suffix.lower() in (".cmd", ".bat"):
        raise ClaudeMissing(
            f"找到的是批次檔 {found}。為了安全不用它（cmd.exe 會重新解析任務文字）。"
            "請改用原生版 claude.exe（`claude install` 或官方安裝說明），"
            "或在 config.toml 的 [claude] bin 寫 claude.exe 的完整路徑。"
        )
    return [found]


# ---------------------------------------------------------------- 執行

@dataclass
class Result:
    argv: list[str]
    cwd: str
    returncode: int | None
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    error: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out and not self.error

    def as_dict(self) -> dict:
        return {
            "argv": self.argv,
            "cwd": self.cwd,
            "returncode": self.returncode,
            "stdout": self.stdout[-4000:],
            "stderr": self.stderr[-4000:],
            "timed_out": self.timed_out,
            "error": self.error,
            "ok": self.ok,
        }


def run(argv: list[str], cwd: Path, *, tmp_dir: Path, timeout: float = 60.0, hide_console: bool = True) -> Result:
    assert_safe(argv)
    cwd = Path(cwd)
    if not cwd.is_dir():
        return Result(argv, str(cwd), None, error=f"資料夾不存在：{cwd}")
    tmp_dir.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    out_path = tmp_dir / f"{token}.out"
    err_path = tmp_dir / f"{token}.err"
    creationflags = 0
    if os.name == "nt" and hide_console:
        # 不要每次輪詢都閃一個黑視窗。`claude --bg` 如果需要主控台才能起背景 session，
        # 在 config.toml 設 hide_console = false（**待在擁有者電腦上確認**）
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    env = dict(os.environ)
    env.setdefault("NO_COLOR", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")  # 只影響 python 寫的子行程（假的 claude）
    result = Result(argv, str(cwd), None)
    try:
        with open(out_path, "wb") as fo, open(err_path, "wb") as fe:
            try:
                proc = subprocess.Popen(
                    argv,
                    cwd=str(cwd),
                    stdin=subprocess.DEVNULL,
                    stdout=fo,
                    stderr=fe,
                    shell=False,
                    env=env,
                    creationflags=creationflags,
                )
            except OSError as e:
                result.error = f"跑不起來：{e}"
                return result
            try:
                result.returncode = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                result.timed_out = True
                try:
                    result.returncode = proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
        result.stdout = out_path.read_bytes().decode("utf-8", errors="replace")
        result.stderr = err_path.read_bytes().decode("utf-8", errors="replace")
    finally:
        for p in (out_path, err_path):
            try:
                p.unlink()
            except OSError:
                pass  # Windows 上背景行程可能還握著；下次起動時清
    return result


def clean_tmp(tmp_dir: Path) -> None:
    if not tmp_dir.is_dir():
        return
    for p in tmp_dir.iterdir():
        if p.suffix in (".out", ".err"):
            try:
                p.unlink()
            except OSError:
                pass


def new_tmp_dir(home: Path) -> Path:
    d = home / "tmp"
    d.mkdir(parents=True, exist_ok=True)
    return d
