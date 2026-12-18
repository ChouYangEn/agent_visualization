"""讀對話檔：token 去重、最後一句、正在用的工具、子 agent、增量讀、找檔。"""

from __future__ import annotations

import json

from app import transcripts
from app.pricing import PriceTable
from conftest import write_jsonl

SID = "11111111-2222-3333-4444-555555555555"


def _assistant(mid, blocks, usage, model="claude-sonnet-5-5", ts="2026-12-18T01:00:00.000Z"):
    """真的 CLI 會把一則訊息的每個區塊各寫一行，共用 message.id 與 usage。"""
    return [
        {"type": "assistant", "uuid": f"{mid}-{i}", "timestamp": ts, "sessionId": SID,
         "message": {"id": mid, "role": "assistant", "model": model, "content": [b], "usage": usage}}
        for i, b in enumerate(blocks)
    ]


def _user(content, ts="2026-12-18T01:00:00.000Z", **extra):
    return {"type": "user", "uuid": "u", "timestamp": ts, "sessionId": SID, "message": {"role": "user", "content": content}, **extra}


U1 = {"input_tokens": 10, "output_tokens": 100, "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 200}
U2 = {"input_tokens": 5, "output_tokens": 50, "cache_read_input_tokens": 3000, "cache_creation_input_tokens": 0}


def _session(tmp_path):
    p = tmp_path / "projects" / "-work-sandbox-app" / f"{SID}.jsonl"
    rows = [
        _user("找出失敗的測試"),
        {"type": "attachment", "uuid": "x", "sessionId": SID},
        *_assistant("msg_1", [{"type": "thinking", "thinking": "想一下"},
                              {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": "python -m unittest"}}], U1),
        _user([{"type": "tool_result", "tool_use_id": "toolu_1", "content": "FAILED (failures=2)", "is_error": True}]),
        *_assistant("msg_2", [{"type": "text", "text": "## 結論\n兩支失敗"}], U2),
        {"type": "cost-state", "sessionId": SID, "totalCostUSD": 0.5, "startTime": 1},
        _user("meta 不算", isMeta=True),
    ]
    write_jsonl(p, rows)
    return p


def test_tokens_are_counted_once_per_message_not_per_line(tmp_path):
    p = _session(tmp_path)
    s = transcripts.Summarizer(PriceTable()).summarize(p)
    t = s.totals
    assert (t.input, t.output, t.cache_read, t.cache_write) == (15, 150, 4000, 200)
    assert s.assistant_messages == 2
    # sonnet-5-5：2／10／寫 2.5／讀 0.10（美元／百萬）
    expected = (15 * 2 + 150 * 10 + 200 * 2.5 + 4000 * 0.10) / 1e6
    assert abs(t.usd - expected) < 1e-12
    assert s.cli_cost_usd() == 0.5
    assert s.context_tokens == 5 + 3000 + 0


def test_last_text_first_user_text_and_tool_resolution(tmp_path):
    p = _session(tmp_path)
    s = transcripts.Summarizer(PriceTable()).summarize(p)
    assert s.first_user_text == "找出失敗的測試"
    assert s.last_text == "## 結論\n兩支失敗"
    assert s.pending_tools == {}
    assert s.current_tool() is None
    assert s.tool_calls == 1


def test_pending_tool_shows_as_current_until_its_result_arrives(tmp_path):
    p = tmp_path / "t.jsonl"
    write_jsonl(p, [_user("go"), *_assistant("m1", [{"type": "tool_use", "id": "t9", "name": "Read", "input": {"file_path": "calc.py"}}], U1)])
    summ = transcripts.Summarizer(PriceTable())
    s = summ.summarize(p)
    assert s.current_tool() == {"name": "Read", "brief": "calc.py"}
    write_jsonl(p, [_user([{"type": "tool_result", "tool_use_id": "t9", "content": "ok"}])])
    s = summ.summarize(p)
    assert s.current_tool() is None


def test_incremental_read_waits_for_a_complete_line(tmp_path):
    p = tmp_path / "t.jsonl"
    write_jsonl(p, _assistant("m1", [{"type": "text", "text": "一"}], U1))
    summ = transcripts.Summarizer(PriceTable())
    assert summ.summarize(p).totals.output == 100
    line = json.dumps(_assistant("m2", [{"type": "text", "text": "二"}], U2)[0], ensure_ascii=False)
    with open(p, "a", encoding="utf-8") as f:
        f.write(line[:20])  # 寫到一半
    assert summ.summarize(p).totals.output == 100
    with open(p, "a", encoding="utf-8") as f:
        f.write(line[20:] + "\n")
    s = summ.summarize(p)
    assert s.totals.output == 150
    assert s.last_text == "二"


def test_truncated_file_is_reread_from_scratch(tmp_path):
    p = tmp_path / "t.jsonl"
    write_jsonl(p, _assistant("m1", [{"type": "text", "text": "一"}], U1) + _assistant("m2", [{"type": "text", "text": "二"}], U2))
    summ = transcripts.Summarizer(PriceTable())
    assert summ.summarize(p).totals.output == 150
    p.write_text("", encoding="utf-8")
    write_jsonl(p, _assistant("m3", [{"type": "text", "text": "三"}], U2))
    assert summ.summarize(p).totals.output == 50


def test_unknown_model_is_counted_but_not_priced(tmp_path):
    p = tmp_path / "t.jsonl"
    write_jsonl(p, _assistant("m1", [{"type": "text", "text": "x"}], U1, model="some-other-model"))
    t = transcripts.Summarizer(PriceTable()).summarize(p).totals
    assert t.output == 100 and t.usd == 0 and t.unpriced == 1


def test_bad_lines_and_non_utf8_bytes_do_not_break_parsing(tmp_path):
    p = tmp_path / "t.jsonl"
    with open(p, "wb") as f:
        f.write(b"not json\n")
        f.write(b'{"type": "user", "message": {"role": "user", "content": "\xff\xfe broken"}}\n')
    write_jsonl(p, _assistant("m1", [{"type": "text", "text": "好"}], U1))
    s = transcripts.Summarizer(PriceTable()).summarize(p)
    assert s.last_text == "好"
    conv = transcripts.conversation(p)
    assert [i["kind"] for i in conv["items"]] == ["user", "assistant"]


def test_conversation_attaches_results_to_tool_calls_and_skips_meta(tmp_path):
    p = _session(tmp_path)
    conv = transcripts.conversation(p)
    kinds = [i["kind"] for i in conv["items"]]
    assert kinds == ["user", "thinking", "tool", "assistant"]
    tool = conv["items"][2]
    assert tool["name"] == "Bash" and tool["brief"] == "python -m unittest"
    assert tool["result"] == "FAILED (failures=2)" and tool["is_error"] is True


def test_conversation_truncates_long_tool_results_and_keeps_the_tail_items(tmp_path):
    p = tmp_path / "t.jsonl"
    rows = []
    for i in range(30):
        rows += _assistant(f"m{i}", [{"type": "tool_use", "id": f"t{i}", "name": "Read", "input": {"file_path": f"f{i}"}}], U1)
        rows.append(_user([{"type": "tool_result", "tool_use_id": f"t{i}", "content": "x" * 5000}]))
    write_jsonl(p, rows)
    conv = transcripts.conversation(p, limit=10)
    assert conv["omitted"] == 20 and len(conv["items"]) == 10
    assert conv["items"][-1]["brief"] == "f29"
    assert len(conv["items"][-1]["result"]) < 1700


def test_subagents_are_listed_with_meta_and_linked_from_the_tool_call(tmp_path):
    p = _session(tmp_path)
    sub_dir = p.with_suffix("") / "subagents"
    write_jsonl(sub_dir / "agent-abc123.jsonl", _assistant("s1", [{"type": "text", "text": "子 agent 說"}], U2, model="claude-haiku-5-5"))
    (sub_dir / "agent-abc123.meta.json").write_text(json.dumps({"description": "對照 README", "agentType": "Explore", "toolUseId": "toolu_1"}), encoding="utf-8")
    subs = transcripts.subagent_files(p)
    assert [s["id"] for s in subs] == ["abc123"]
    assert subs[0]["meta"]["description"] == "對照 README"
    conv = transcripts.conversation(p, subagents=subs)
    tool = next(i for i in conv["items"] if i["kind"] == "tool")
    assert tool["subagent"] == "abc123"
    sub_conv = transcripts.conversation(subs[0]["path"])
    assert sub_conv["items"][0]["text"] == "子 agent 說"


def test_slug_matches_claude_code_folder_names():
    # 這個容器裡看到的真實資料夾名就是這個規則（路徑換成虛構的）
    assert transcripts.slug("/home/me/sandbox-app") == "-home-me-sandbox-app"
    assert transcripts.slug("C:\\work\\sandbox-app") == "C--work-sandbox-app"
    assert transcripts.slug("C:/Users/me/my app.v2") == "C--Users-me-my-app-v2"
    # 非英數（含中文）每個字換一個 -；BMP 以外的字換兩個（JavaScript 的 UTF-16）
    assert transcripts.slug("/work/專案") == "-work---"
    assert transcripts.slug("/work/\U0001F600") == "-work---"


def test_find_transcript_falls_back_to_scanning(tmp_path):
    home = tmp_path / "claude"
    p = write_jsonl(home / "projects" / "some-odd-slug" / f"{SID}.jsonl", [_user("hi")])
    assert transcripts.find_transcript(home, SID, "/work/sandbox-app") == p
    q = write_jsonl(home / "projects" / "-work-sandbox-app" / f"{SID.replace('1', '9')}.jsonl", [_user("hi")])
    assert transcripts.find_transcript(home, SID.replace("1", "9"), "/work/sandbox-app") == q
    assert transcripts.find_transcript(home, "00000000-0000-0000-0000-000000000000", "/x") is None


def test_by_day_buckets_follow_message_timestamps(tmp_path):
    p = tmp_path / "t.jsonl"
    write_jsonl(p, _assistant("m1", [{"type": "text", "text": "a"}], U1, ts="2026-12-01T12:00:00Z")
                + _assistant("m2", [{"type": "text", "text": "b"}], U2, ts="2026-12-18T12:00:00Z"))
    s = transcripts.Summarizer(PriceTable()).summarize(p)
    assert sum(t.output for t in s.by_day.values()) == 150
    assert len(s.by_day) == 2
