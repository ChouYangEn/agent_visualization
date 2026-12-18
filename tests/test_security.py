"""本機 server 的三道門：Host、token、Origin；沒有 CORS；API 不收指令字串。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.server import create_app
from conftest import BASE_URL, TOKEN, fake_calls


@pytest.fixture
def raw(cfg):
    """不自動帶 token 的 client。"""
    app = create_app(cfg, token=TOKEN, start_poller=False)
    with TestClient(app, base_url=BASE_URL) as c:
        yield c


@pytest.mark.parametrize("method, path", [
    ("GET", "/api/floor"), ("GET", "/api/shelf"), ("GET", "/api/meta"),
    ("POST", "/api/dispatch"), ("POST", "/api/preview"), ("POST", "/api/refresh"),
    ("POST", "/api/agents/11111111-2222-3333-4444-555555555555/stop"),
    ("POST", "/api/agents/11111111-2222-3333-4444-555555555555/talk"),
    ("POST", "/api/robots/copy"), ("POST", "/api/robots/save"),
])
def test_api_without_token_is_403(raw, method, path):
    r = raw.request(method, path, json={})
    assert r.status_code == 403


def test_wrong_token_is_403(raw):
    assert raw.get("/api/floor", headers={"X-AV-Token": "nope"}).status_code == 403
    assert raw.get("/api/floor", headers={"X-AV-Token": TOKEN}).status_code == 200


def test_token_in_query_string_is_not_accepted(raw):
    assert raw.get(f"/api/floor?token={TOKEN}").status_code == 403


@pytest.mark.parametrize("host", ["evil.example", "127.0.0.1:9999", "localhost", "0.0.0.0:8791", "attacker.com:8791", ""])
def test_bad_host_is_403_even_for_the_page(raw, host):
    assert raw.get("/", headers={"Host": host}).status_code == 403
    assert raw.get("/api/floor", headers={"Host": host, "X-AV-Token": TOKEN}).status_code == 403


def test_good_hosts(raw):
    assert raw.get("/", headers={"Host": "127.0.0.1:8791"}).status_code == 200
    assert raw.get("/", headers={"Host": "localhost:8791"}).status_code == 200


def test_foreign_origin_is_403(raw):
    r = raw.post("/api/preview", json={}, headers={"X-AV-Token": TOKEN, "Origin": "https://evil.example"})
    assert r.status_code == 403
    r = raw.post("/api/preview", json={"robot": "scout", "desk": "main", "task": "t"},
                 headers={"X-AV-Token": TOKEN, "Origin": "http://127.0.0.1:8791"})
    assert r.status_code == 200


def test_no_cors_headers_even_on_preflight(raw):
    r = raw.options("/api/dispatch", headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "x-av-token",
    })
    assert "access-control-allow-origin" not in {k.lower() for k in r.headers}


def test_page_carries_token_and_strict_headers(raw):
    r = raw.get("/")
    assert TOKEN in r.text
    assert r.headers["x-frame-options"] == "DENY"
    assert "script-src 'self'" in r.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["cache-control"] == "no-store"


def test_each_app_gets_a_random_token(cfg):
    a = create_app(cfg, start_poller=False)
    b = create_app(cfg, start_poller=False)
    assert a.state.token != b.state.token and len(a.state.token) >= 32


def test_api_rejects_commands_and_unknown_fields_do_nothing(client, claude_home):
    # 有人想塞指令：欄位裡放 argv 或 shell 字串，都不會被拿來執行
    r = client.post("/api/dispatch", json={
        "robot": "scout; rm -rf /", "desk": "main", "task": "t", "argv": ["sh", "-c", "echo pwned"], "cmd": "echo pwned",
    })
    assert r.status_code == 400
    r = client.post("/api/dispatch", json={"robot": "scout", "desk": "../../etc", "task": "t"})
    assert r.status_code == 400
    r = client.post("/api/dispatch", json={"robot": "scout", "desk": "main", "task": "t", "permission_mode": "bypassPermissions"})
    assert r.status_code == 400
    assert [c for c in fake_calls(claude_home) if "--bg" in c["argv"]] == []


def test_path_traversal_in_urls_is_rejected(client):
    assert client.get("/api/agents/..%2F..%2Fetc/conversation").status_code in (400, 404)
    assert client.get("/api/robots/project/..%2Fsecret?project=sandbox").status_code in (400, 404)
    assert client.get("/api/robots/user/scout").status_code in (200, 404)
    assert client.get("/api/robots/project/scout?project=../../x").status_code == 400
    r = client.get("/api/agents/11111111-2222-3333-4444-555555555555/conversation?subagent=../x")
    assert r.status_code in (400, 404)
