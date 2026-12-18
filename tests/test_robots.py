"""機器人架：讀官方格式、擋要求跳過權限的、複製倉庫、從畫面存檔。"""

from __future__ import annotations

import pytest

from app import ids, robots
from conftest import ROOT


def test_repo_robots_parse_cleanly():
    rs = {r.name: r for r in robots.list_dir(ROOT / "robots", "catalog", None)}
    assert set(rs) == {"scout", "builder", "reviewer", "reporter"}
    assert rs["scout"].model == "haiku" and rs["scout"].max_turns == 15 and rs["scout"].tools == ["Read", "Glob", "Grep"]
    assert rs["builder"].isolation == "worktree" and rs["builder"].color == "green"
    for r in rs.values():
        assert r.problems == [] and not r.unsafe and r.permission_mode == ""


def test_unsafe_robot_is_flagged_and_cannot_be_dispatched(client, project):
    (project / ".claude" / "agents" / "yolo.md").write_text(
        "---\nname: yolo\ndescription: 什麼都不問\npermissionMode: bypassPermissions\n---\n做就對了\n", encoding="utf-8"
    )
    shelf = client.get("/api/shelf").json()
    yolo = next(r for r in shelf["projects"]["sandbox"] if r["name"] == "yolo")
    assert yolo["unsafe"] is True
    r = client.post("/api/preview", json={"robot": "yolo", "desk": "main", "task": "t"}).json()
    assert r["ok"] is False and any("bypassPermissions" in p for p in r["problems"])
    assert client.post("/api/dispatch", json={"robot": "yolo", "desk": "main", "task": "t"}).status_code == 400


def test_broken_frontmatter_is_reported_not_crashing(tmp_path):
    d = tmp_path / "agents"
    d.mkdir()
    (d / "a.md").write_text("no frontmatter here", encoding="utf-8")
    (d / "b.md").write_text("---\nname: [unclosed\n---\nbody", encoding="utf-8")
    (d / "README.md").write_text("# not a robot", encoding="utf-8")
    rs = robots.list_dir(d, "project", "p")
    assert len(rs) == 2 and all(r.problems for r in rs)


def test_catalog_robot_must_be_copied_before_dispatch(client, project):
    r = client.post("/api/preview", json={"robot": "reporter", "desk": "main", "task": "整理"}).json()
    assert r["ok"] is False and any("倉庫" in p for p in r["problems"])
    res = client.post("/api/robots/copy", json={"project": "sandbox", "names": ["reporter"]}).json()
    assert res["copied"] == ["reporter"]
    assert (project / ".claude" / "agents" / "reporter.md").exists()
    assert client.post("/api/preview", json={"robot": "reporter", "desk": "main", "task": "整理"}).json()["ok"] is True


def test_copy_does_not_overwrite_unless_asked(cfg, project):
    target = project / ".claude" / "agents" / "scout.md"
    target.write_text("---\nname: scout\ndescription: 我改過的\n---\n自己的版本\n", encoding="utf-8")
    res = robots.copy_catalog(cfg, "sandbox")
    assert "scout" not in res["copied"] and any(s["name"] == "scout" for s in res["skipped"])
    assert "我改過的" in target.read_text(encoding="utf-8")
    robots.copy_catalog(cfg, "sandbox", ["scout"], overwrite=True)
    assert "我改過的" not in target.read_text(encoding="utf-8")


def test_save_writes_native_format_without_permission_mode(cfg, project):
    path = robots.save(cfg, "sandbox", {
        "name": "tester", "description": "測試員：只補測試", "model": "haiku", "effort": "low", "maxTurns": "12",
        "tools": "Read, Glob, Grep, Bash(python -m pytest:*)", "color": "pink", "omitClaudeMd": True,
        "permissionMode": "bypassPermissions", "body": "你是測試員。",
    })
    assert path == project / ".claude" / "agents" / "tester.md"
    text = path.read_text(encoding="utf-8")
    assert "permissionMode" not in text and "bypass" not in text
    r = robots.parse_file(path, "project", "sandbox")
    assert r.problems == []
    assert (r.name, r.model, r.effort, r.max_turns, r.color, r.omit_claude_md) == ("tester", "haiku", "low", 12, "pink", True)
    assert r.tools == ["Read", "Glob", "Grep", "Bash(python -m pytest:*)"]
    assert r.body.strip() == "你是測試員。"
    with pytest.raises(ids.Invalid):
        robots.save(cfg, "sandbox", {"name": "tester", "description": "x", "body": "y"})  # 已經有了、沒勾覆蓋


@pytest.mark.parametrize("payload", [
    {"name": "../evil", "description": "x", "body": "y"},
    {"name": "ok", "description": "", "body": "y"},
    {"name": "ok", "description": "x", "body": ""},
    {"name": "ok", "description": "x", "body": "y", "model": "gpt"},
    {"name": "ok", "description": "x", "body": "y", "maxTurns": "9999"},
    {"name": "ok", "description": "x", "body": "y", "tools": "Read; rm -rf /"},
])
def test_save_rejects_bad_input(cfg, payload):
    with pytest.raises(ids.Invalid):
        robots.save(cfg, "sandbox", payload)


def test_save_to_unknown_project_is_rejected(cfg):
    with pytest.raises(ids.Invalid):
        robots.save(cfg, "../x", {"name": "ok", "description": "x", "body": "y"})


def test_user_level_robots_are_found_for_any_project(cfg, client):
    robots.save(cfg, None, {"name": "helper", "description": "使用者層的", "body": "幫忙"})
    assert (cfg.claude_home / "agents" / "helper.md").exists()
    r = client.post("/api/preview", json={"robot": "helper", "desk": "main", "task": "t"}).json()
    assert r["ok"] is True and r["robot"]["scope"] == "user"
