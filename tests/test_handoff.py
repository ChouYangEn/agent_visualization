"""交棒的 prompt：原本的任務＋前一棒的回報；團隊只提議下一棒。"""

from __future__ import annotations

from app import handoff
from app.config import Team, TeamStep
from app.ids import MAX_TASK_CHARS


def test_compose_has_original_task_report_and_team_position():
    text = handoff.compose(
        prev_name="偵察-bug", prev_robot="scout", original_task="找出失敗的測試",
        report="calc.py:8 除以零", prev_desk="主桌", prev_dir="C:/work/sandbox-app",
        team_name="修 bug 小隊", step_no=2, step_total=4,
    )
    assert "修 bug 小隊」的第 2/4 棒" in text
    assert "偵察-bug（機器人 scout）" in text
    assert "## 原本的任務\n找出失敗的測試" in text
    assert "## 前一棒的回報\ncalc.py:8 除以零" in text
    assert "主桌（C:/work/sandbox-app）" in text


def test_compose_without_team_or_report():
    text = handoff.compose(prev_name="a", prev_robot=None, original_task="", report="")
    assert "你接的是 a 的棒子" in text
    assert "沒有記到原本的任務" in text
    assert "前一棒沒有留下文字回報" in text


def test_compose_never_exceeds_the_argv_budget():
    text = handoff.compose(prev_name="a", prev_robot="b", original_task="任" * 50000, report="報" * 100000)
    assert len(text) <= MAX_TASK_CHARS
    assert "後面省略" in text


def test_next_step():
    t = Team(id="t", name="t", steps=[TeamStep("scout", "main"), TeamStep("builder", "fix-bug")])
    i, step = handoff.next_step(t, 0)
    assert (i, step.robot, step.desk) == (1, "builder", "fix-bug")
    assert handoff.next_step(t, 1) is None
    assert handoff.next_step(None, 0) is None
    assert handoff.next_step(t, None) is None
