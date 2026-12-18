"""`claude agents --json` 的解析與狀態字對照。"""

from __future__ import annotations

import json

import pytest

from app import agents


@pytest.mark.parametrize(
    "raw, want",
    [
        ("busy", "working"),       # 2.1.352 實際看過
        ("idle", "idle"),          # 2.1.352 實際看過
        ("Working", "working"),
        ("needs_input", "needs_input"),
        ("Needs input", "needs_input"),
        ("waiting", "needs_input"),
        ("awaiting-approval", "needs_input"),
        ("completed", "completed"),
        ("Ready for review", "completed"),
        ("failed", "failed"),
        ("error", "failed"),
        ("stopped", "stopped"),
        ("killed", "stopped"),
        ("something-new", "unknown"),
        ("", "unknown"),
        (None, "unknown"),
    ],
)
def test_status_words_map_to_six_states(raw, want):
    assert agents.normalize_status(raw) == want


def test_parse_real_shape_seen_on_2_1_352():
    # 欄位照實際輸出；值是虛構的
    out = json.dumps([
        {"pid": 378, "cwd": "/work/sandbox-app", "kind": "interactive", "startedAt": 1797607508602,
         "sessionId": "1A2B3C4D-0000-4000-8000-00000000ABCD", "name": "sandbox-app-51", "status": "busy"}
    ], indent=2)
    [a] = agents.parse(out)
    assert a["session_id"] == "1a2b3c4d-0000-4000-8000-00000000abcd"
    assert a["status"] == "working" and a["status_raw"] == "busy"
    assert a["started_at"] == pytest.approx(1797607508.602)
    assert a["kind"] == "interactive"
    assert a["short_id"] == ""


def test_parse_tolerates_extra_fields_noise_before_json_and_short_id_names():
    out = "warning: something\n" + json.dumps([{"sessionId": "a", "id": "abc12345", "state": "done", "extra": 1}])
    [a] = agents.parse(out)
    assert a["short_id"] == "abc12345" and a["status"] == "completed"
    assert agents.parse("") == []
    with pytest.raises(ValueError):
        agents.parse("{}")


def test_alive_means_a_resume_would_fork():
    assert agents.is_alive("working") and agents.is_alive("needs_input") and agents.is_alive("idle")
    assert not agents.is_alive("completed") and not agents.is_alive("stopped") and not agents.is_alive("gone")
