"""交棒：把前一棒的回報＋原本的任務組成下一棒的任務草稿。

只**組字串**，不開 session。人看過、改過，自己按「開工」才會開下一棒。
團隊（config.toml 的 [[teams]]）只是一串排好順序的機器人：它只「提議」下一棒是誰、在哪張桌子。
"""

from __future__ import annotations

from .ids import MAX_TASK_CHARS

ORIGINAL_LIMIT = 4000


def _clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + f"\n…（後面省略 {len(text) - limit} 字）"


def compose(
    *,
    prev_name: str,
    prev_robot: str | None,
    original_task: str,
    report: str,
    prev_desk: str | None = None,
    prev_dir: str | None = None,
    team_name: str | None = None,
    step_no: int | None = None,
    step_total: int | None = None,
) -> str:
    who = prev_name + (f"（機器人 {prev_robot}）" if prev_robot else "")
    head = []
    if team_name and step_no and step_total:
        head.append(f"這是「{team_name}」的第 {step_no}/{step_total} 棒。前一棒是 {who}，它已經做完。")
    else:
        head.append(f"你接的是 {who} 的棒子，它已經做完。")
    if prev_desk:
        where = f"前一棒的工作桌：{prev_desk}"
        if prev_dir:
            where += f"（{prev_dir}）"
        head.append(where + "。")
    head_text = "\n".join(head)

    original = _clip(original_task, ORIGINAL_LIMIT) or "（沒有記到原本的任務）"
    tail = (
        "## 你這一棒\n"
        "照你自己的角色處理上面的回報。只做你這一棒的事；不確定的地方寫進你的回報，不要自己擴大範圍。"
    )
    fixed = len(head_text) + len(original) + len(tail) + 200
    budget = max(1000, MAX_TASK_CHARS - fixed)
    rep = _clip(report, budget) or "（前一棒沒有留下文字回報；請先看它改了什麼再開始）"
    return f"{head_text}\n\n## 原本的任務\n{original}\n\n## 前一棒的回報\n{rep}\n\n{tail}"


def next_step(team, step: int | None) -> tuple[int, object] | None:
    """團隊的下一棒：(index, TeamStep)；沒有下一棒回 None。"""
    if team is None or step is None:
        return None
    i = step + 1
    if 0 <= i < len(team.steps):
        return i, team.steps[i]
    return None
