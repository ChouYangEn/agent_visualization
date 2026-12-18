"""本機的 web server。只綁 127.0.0.1。

安全的三道門（每一個 request 都過）：
1. **Host 檢查**：Host 標頭只接受 `127.0.0.1:<port>`／`localhost:<port>`（擋 DNS rebinding）。
2. **Token**：每次起動隨機產生一個；`/api/` 底下全部（讀的也算）都要帶 `X-AV-Token`。
   網頁從 `/` 拿到（放在 meta 標籤裡）；別的網站讀不到 `/` 的內容（同源政策＋沒有開 CORS）。
3. **Origin 檢查**：有帶 Origin 的 request，Origin 必須是自己。

API 不接受任何指令字串：只收機器人名字、工作桌 id、任務文字、session id，全部驗證過才用。
"""

from __future__ import annotations

import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import __version__, actions, ids, robots, transcripts
from .config import Config
from .floor import Poller
from .state import State

WEB = Path(__file__).resolve().parent / "web"

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)


def _err(message: str, status: int, detail: dict | None = None) -> JSONResponse:
    return JSONResponse({"ok": False, "error": message, **(detail or {})}, status_code=status)


def create_app(
    cfg: Config,
    *,
    token: str | None = None,
    start_poller: bool = True,
    extra_hosts: tuple[str, ...] = (),
) -> FastAPI:
    token = token or secrets.token_urlsafe(32)
    cfg.home.mkdir(parents=True, exist_ok=True)
    state = State(cfg.home / "state.json")
    summarizer = transcripts.Summarizer(cfg.prices)
    poller = Poller(cfg, state, summarizer)
    allowed_hosts = {f"127.0.0.1:{cfg.port}", f"localhost:{cfg.port}", *extra_hosts}
    allowed_origins = {f"http://{h}" for h in allowed_hosts}

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if start_poller:
            poller.start()
        try:
            yield
        finally:
            poller.stop()

    app = FastAPI(
        title="agent_visualization", version=__version__, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )
    app.state.cfg = cfg
    app.state.token = token
    app.state.poller = poller
    app.state.av_state = state
    templates = Jinja2Templates(directory=str(WEB / "templates"))

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = request.headers.get("host", "")
        if host not in allowed_hosts:
            return _err("Host 不對（這個 server 只給本機的瀏覽器用）", 403)
        path = request.url.path
        if path.startswith("/api/"):
            origin = request.headers.get("origin")
            if origin and origin not in allowed_origins:
                return _err("Origin 不對", 403)
            got = request.headers.get("x-av-token", "")
            if not secrets.compare_digest(got.encode("utf-8"), token.encode("utf-8")):
                return _err("缺少或錯誤的 token（重新整理頁面）", 403)
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = CSP
        if path.startswith("/api/") or path == "/":
            response.headers["Cache-Control"] = "no-store"
        return response

    app.mount("/static", StaticFiles(directory=str(WEB / "static")), name="static")

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        return templates.TemplateResponse(
            request,
            "index.html",
            {"token": token, "version": __version__},
        )

    # ------------------------------------------------------------ 讀

    @app.get("/api/floor")
    def api_floor(rev: str = ""):
        poller.touch()
        snap = poller.snapshot()
        if rev and rev == snap.get("rev"):
            return {"rev": rev, "unchanged": True}
        return snap

    @app.post("/api/refresh")
    def api_refresh():
        poller.touch()
        return poller.poll_once()

    @app.get("/api/meta")
    def api_meta():
        return {
            "version": __version__,
            "projects": [{"id": p.id, "name": p.name, "path": str(p.path), "exists": p.path.is_dir()} for p in cfg.projects.values()],
            "desks": [{"id": d.id, "name": d.name, "project": d.project, "worktree": d.worktree} for d in cfg.desks.values()],
            "permission_modes": list(actions.cli.PERMISSION_MODES),
            "models": list(robots.MODELS),
            "efforts": list(robots.EFFORTS),
            "colors": list(robots.COLORS),
            "config": str(cfg.source) if cfg.source else "",
            "claude_home": str(cfg.claude_home),
            "pass_session_id": cfg.pass_session_id,
            "warnings": cfg.warnings,
        }

    @app.get("/api/shelf")
    def api_shelf():
        return robots.shelf(cfg)

    @app.get("/api/robots/{scope}/{name}")
    def api_robot(scope: str, name: str, project: str = ""):
        try:
            n = ids.robot(name)
            if scope == "project":
                pid = ids.ident(project, "專案 id")
                if pid not in cfg.projects:
                    return _err("沒有這個專案", 404)
                d = cfg.project_agents_dir(pid)
            elif scope == "user":
                d, pid = cfg.user_agents_dir(), None
            elif scope == "catalog":
                d, pid = cfg.catalog_dir, None
            else:
                return _err("scope 只能是 project／user／catalog", 400)
        except ids.Invalid as e:
            return _err(str(e), 400)
        for r in robots.list_dir(d, scope, pid):
            if r.name == n:
                return r.as_dict(with_body=True)
        return _err("找不到這隻機器人", 404)

    @app.get("/api/agents/{key}/conversation")
    def api_conversation(key: str, subagent: str = "", limit: int = 300):
        try:
            return actions.conversation(cfg, state, poller, key, subagent or None, max(10, min(limit, 2000)))
        except ids.Invalid as e:
            return _err(str(e), 400)
        except actions.ActionError as e:
            return _err(str(e), e.status, e.detail)

    @app.get("/api/agents/{key}/logs")
    def api_logs(key: str):
        try:
            return actions.logs(cfg, state, poller, key)
        except ids.Invalid as e:
            return _err(str(e), 400)
        except actions.ActionError as e:
            return _err(str(e), e.status, e.detail)

    # ------------------------------------------------------------ 只算、不動

    @app.post("/api/preview")
    async def api_preview(request: Request):
        payload = await _json(request)
        try:
            return actions.preview(cfg, state, payload)
        except (ids.Invalid, actions.cli.UnsafeArgv) as e:
            return _err(str(e), 400)

    @app.post("/api/agents/{key}/handoff")
    async def api_handoff(key: str, request: Request):
        payload = await _json(request)
        try:
            return actions.handoff_draft(cfg, state, poller, key, payload.get("robot") or None, payload.get("desk") or None)
        except ids.Invalid as e:
            return _err(str(e), 400)
        except actions.ActionError as e:
            return _err(str(e), e.status, e.detail)

    @app.post("/api/teams/{team_id}/draft")
    async def api_team_draft(team_id: str, request: Request):
        payload = await _json(request)
        try:
            return actions.team_start_draft(cfg, state, team_id, payload.get("desk") or None)
        except ids.Invalid as e:
            return _err(str(e), 400)
        except actions.ActionError as e:
            return _err(str(e), e.status, e.detail)

    # ------------------------------------------------------------ 會動東西的（全部要人按）

    @app.post("/api/dispatch")
    async def api_dispatch(request: Request):
        payload = await _json(request)
        try:
            return actions.dispatch(cfg, state, poller, payload)
        except (ids.Invalid, actions.cli.UnsafeArgv) as e:
            return _err(str(e), 400)
        except actions.ActionError as e:
            return _err(str(e), e.status, e.detail)

    @app.post("/api/agents/{key}/talk")
    async def api_talk(key: str, request: Request):
        payload = await _json(request)
        try:
            return actions.talk(cfg, state, poller, key, payload.get("message", ""), bool(payload.get("stop_first")))
        except (ids.Invalid, actions.cli.UnsafeArgv) as e:
            return _err(str(e), 400)
        except actions.ActionError as e:
            return _err(str(e), e.status, e.detail)

    @app.post("/api/agents/{key}/stop")
    def api_stop(key: str):
        try:
            return actions.stop(cfg, state, poller, key)
        except ids.Invalid as e:
            return _err(str(e), 400)
        except actions.ActionError as e:
            return _err(str(e), e.status, e.detail)

    @app.post("/api/agents/{key}/hide")
    def api_hide(key: str):
        try:
            return actions.hide(state, poller, key)
        except ids.Invalid as e:
            return _err(str(e), 400)
        except actions.ActionError as e:
            return _err(str(e), e.status, e.detail)

    @app.post("/api/agents/{key}/rm")
    def api_rm(key: str):
        try:
            return actions.remove(cfg, state, poller, key)
        except ids.Invalid as e:
            return _err(str(e), 400)
        except actions.ActionError as e:
            return _err(str(e), e.status, e.detail)

    @app.post("/api/agents/{key}/rename")
    async def api_rename(key: str, request: Request):
        payload = await _json(request)
        try:
            return actions.rename(state, poller, key, payload.get("name"))
        except ids.Invalid as e:
            return _err(str(e), 400)

    @app.post("/api/robots/copy")
    async def api_copy(request: Request):
        payload = await _json(request)
        try:
            return robots.copy_catalog(cfg, payload.get("project"), payload.get("names") or None, bool(payload.get("overwrite")))
        except ids.Invalid as e:
            return _err(str(e), 400)

    @app.post("/api/robots/save")
    async def api_save(request: Request):
        payload = await _json(request)
        try:
            path = robots.save(cfg, payload.get("project") or None, payload.get("robot") or {}, bool(payload.get("overwrite")))
            return {"ok": True, "file": path.name}
        except ids.Invalid as e:
            return _err(str(e), 400)

    return app


async def _json(request: Request) -> dict:
    try:
        data = await request.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}
