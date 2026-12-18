"""從外面進來的名字與 id：不合規則的一律擋掉，不讓 `..`、`/`、開頭的 `-` 進路徑或 argv。"""

from __future__ import annotations

import pytest

from app import ids


@pytest.mark.parametrize("bad", ["", "../scout", "scout/../../x", "a b", "-rf", "--agent", "scout.md", "x" * 65, "偵察", "a\\b", "a\nb"])
def test_bad_robot_names(bad):
    with pytest.raises(ids.Invalid):
        ids.robot(bad)


@pytest.mark.parametrize("good", ["scout", "code-reviewer", "r2_d2", "A1"])
def test_good_robot_names(good):
    assert ids.robot(good) == good


@pytest.mark.parametrize("bad", ["", "..", "../x", "a/b", "-w", ".hidden", "a..b", "x" * 65])
def test_bad_worktree_names(bad):
    with pytest.raises(ids.Invalid):
        ids.worktree(bad)


def test_good_worktree_names():
    assert ids.worktree("fix-bug") == "fix-bug"
    assert ids.worktree("v1.2") == "v1.2"


@pytest.mark.parametrize("bad", ["", "not-a-uuid", "../../etc/passwd", "11111111-2222-3333-4444-55555555555", "11111111-2222-3333-4444-555555555555/.."])
def test_bad_session_ids(bad):
    with pytest.raises(ids.Invalid):
        ids.session_id(bad)


def test_session_id_is_lowercased():
    assert ids.session_id("ABCDEF12-2222-3333-4444-555555555555") == "abcdef12-2222-3333-4444-555555555555"


@pytest.mark.parametrize("bad", ["", "../x", "a/b", "-x", "a b", "x" * 65])
def test_bad_keys_and_short_ids(bad):
    with pytest.raises(ids.Invalid):
        ids.key(bad)
    with pytest.raises(ids.Invalid):
        ids.short_id(bad)


@pytest.mark.parametrize("bad", ["", "../x", "a/b", "a.b"])
def test_bad_subagent_ids(bad):
    with pytest.raises(ids.Invalid):
        ids.subagent(bad)


def test_display_names():
    assert ids.display_name("  偵察 - bug  ") == "偵察 - bug"
    assert ids.display_name("a\nb") == "a b"
    for bad in ("", "   ", "-n", "--dangerously-skip-permissions", "x" * 81):
        with pytest.raises(ids.Invalid):
            ids.display_name(bad)


def test_task_text_that_looks_like_a_flag_becomes_plain_text():
    assert ids.task_text("--dangerously-skip-permissions") == " --dangerously-skip-permissions"
    assert ids.task_text("- 列表開頭") == " - 列表開頭"
    assert ids.task_text("正常\r\n任務\x00") == "正常\n任務"
    with pytest.raises(ids.Invalid):
        ids.task_text("   ")
    with pytest.raises(ids.Invalid):
        ids.task_text("x" * (ids.MAX_TASK_CHARS + 1))
