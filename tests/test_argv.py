"""argv 的形狀，以及「永遠不會出現跳過權限的旗標」。"""

from __future__ import annotations

import itertools
import os

import pytest

from app import cli

BASE = ["claude"]
FORBIDDEN = ("--dangerously-skip-permissions", "--allow-dangerously-skip-permissions", "bypassPermissions", "dontAsk")


def test_dispatch_argv_exact_shape():
    argv = cli.dispatch_argv(BASE, robot="scout", name="偵察-1", task="找 bug")
    assert argv == ["claude", "--bg", "--agent", "scout", "-n", "偵察-1", "找 bug"]


def test_dispatch_argv_with_everything():
    argv = cli.dispatch_argv(
        BASE, robot="builder", name="工人", task="修好", worktree="fix-bug",
        session_id="11111111-2222-3333-4444-555555555555", permission_mode="acceptEdits",
    )
    assert argv == [
        "claude", "--bg", "--agent", "builder", "-n", "工人",
        "--session-id", "11111111-2222-3333-4444-555555555555",
        "-w", "fix-bug", "--permission-mode", "acceptEdits", "修好",
    ]


def test_default_mode_sends_no_permission_flag_and_plan_does():
    assert "--permission-mode" not in cli.dispatch_argv(BASE, robot="r", name="n", task="t", permission_mode="default")
    assert cli.dispatch_argv(BASE, robot="r", name="n", task="t", permission_mode="plan")[-3:-1] == ["--permission-mode", "plan"]


@pytest.mark.parametrize("mode", ["bypassPermissions", "dontAsk", "auto", "manual", "", "acceptedits"])
def test_other_permission_modes_are_refused(mode):
    with pytest.raises(cli.UnsafeArgv):
        cli.dispatch_argv(BASE, robot="r", name="n", task="t", permission_mode=mode)


def test_no_combination_ever_contains_a_forbidden_flag():
    combos = itertools.product(
        ["scout", "builder"], ["n"], ["t", "x y"], [None, "wt"], [None, "11111111-2222-3333-4444-555555555555"], cli.PERMISSION_MODES
    )
    for robot, name, task, wt, sid, mode in combos:
        argv = cli.dispatch_argv(BASE, robot=robot, name=name, task=task, worktree=wt, session_id=sid, permission_mode=mode)
        assert not set(argv) & set(FORBIDDEN)
    for argv in (
        cli.talk_argv(BASE, session_id="11111111-2222-3333-4444-555555555555", message="接著做"),
        cli.stop_argv(BASE, "abc"),
        cli.rm_argv(BASE, "abc"),
        cli.logs_argv(BASE, "abc"),
        cli.agents_argv(BASE),
    ):
        assert not set(argv) & set(FORBIDDEN)


def test_other_commands_exact_shape():
    sid = "11111111-2222-3333-4444-555555555555"
    assert cli.talk_argv(BASE, session_id=sid, message="m") == ["claude", "--bg", "--resume", sid, "m"]
    assert cli.stop_argv(BASE, "abc") == ["claude", "stop", "abc"]
    assert cli.rm_argv(BASE, "abc") == ["claude", "rm", "abc"]
    assert cli.logs_argv(BASE, "abc") == ["claude", "logs", "abc"]
    assert cli.agents_argv(BASE) == ["claude", "agents", "--json", "--all"]
    assert cli.agents_argv(BASE, False) == ["claude", "agents", "--json"]


@pytest.mark.parametrize(
    "argv",
    [
        ["claude", "--dangerously-skip-permissions"],
        ["claude", "--allow-dangerously-skip-permissions", "x"],
        ["claude", "--dangerously-skip-permissions=true"],
        ["claude", "--dangerously-anything-new"],
        ["claude", "--permission-mode", "bypassPermissions"],
        ["claude", "--permission-mode=dontAsk"],
        ["claude", "--permission-mode", "auto"],
        ["claude", "--permission-mode"],
        ["claude", "agents", "bypassPermissions"],
        "claude --bg",  # 字串不行，一定要 list
    ],
)
def test_assert_safe_refuses(argv):
    with pytest.raises(cli.UnsafeArgv):
        cli.assert_safe(argv)


def test_runner_refuses_unsafe_argv_before_spawning(tmp_path):
    with pytest.raises(cli.UnsafeArgv):
        cli.run(["python", "--dangerously-skip-permissions"], tmp_path, tmp_dir=tmp_path / "tmp")


def test_runner_uses_shell_false_and_reads_utf8(tmp_path):
    import sys

    # 如果經過 shell，; 後面那段會被執行；不經過 shell 就只是 argv 的一個字串
    marker = tmp_path / "pwned"
    script = "import sys; sys.stdout.buffer.write(('｜'.join(sys.argv[1:])).encode('utf-8'))"
    res = cli.run([sys.executable, "-c", script, "中文 & echo x", f"; touch {marker}"], tmp_path, tmp_dir=tmp_path / "tmp")
    assert res.ok
    assert res.stdout == f"中文 & echo x｜; touch {marker}"
    assert not marker.exists()


def test_runner_does_not_wait_for_grandchildren_holding_stdout(tmp_path):
    """`claude --bg` 會留一個背景行程；它握著 stdout 也不能讓我們卡住。"""
    import sys
    import time

    script = (
        "import subprocess, sys; "
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(8)']); "
        "print('started')"
    )
    t0 = time.time()
    res = cli.run([sys.executable, "-c", script], tmp_path, tmp_dir=tmp_path / "tmp", timeout=20)
    assert res.ok and "started" in res.stdout
    assert time.time() - t0 < 6


def test_runner_reports_missing_cwd(tmp_path):
    res = cli.run(["claude", "agents", "--json"], tmp_path / "nope", tmp_dir=tmp_path / "tmp")
    assert not res.ok and "不存在" in res.error


def test_base_command_runs_py_files_with_this_python(tmp_path):
    import sys

    f = tmp_path / "fake.py"
    f.write_text("print(1)", encoding="utf-8")
    assert cli.base_command(str(f)) == [sys.executable, str(f.resolve())]
    with pytest.raises(cli.ClaudeMissing):
        cli.base_command(str(tmp_path / "missing.py"))
    with pytest.raises(cli.ClaudeMissing):
        cli.base_command("definitely-not-a-real-claude-binary-xyz")


@pytest.mark.skipif(os.name != "nt", reason="只有 Windows 會找到 .cmd")
def test_windows_batch_shims_are_refused(tmp_path, monkeypatch):
    shim = tmp_path / "claude.cmd"
    shim.write_text("@echo off", encoding="utf-8")
    monkeypatch.setattr(cli.shutil, "which", lambda name: str(shim))
    with pytest.raises(cli.ClaudeMissing):
        cli.base_command("claude")
