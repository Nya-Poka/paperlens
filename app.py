"""Read-only PaperLens website. Run with uvicorn app:app --no-access-log."""
import logging
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

import engine
import federated

STATIC = Path(__file__).resolve().parent / "static"
log = logging.getLogger("uvicorn.error")


def error(status, code, message):
    return JSONResponse({"code": code, "message": message}, status_code=status)


def create_app(path=engine.DB_PATH):
    @asynccontextmanager
    async def lifespan(app):
        engine.init_db(path)
        yield

    api = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @api.middleware("http")
    async def record(request, call_next):
        start = perf_counter()
        response = await call_next(request)
        elapsed = (perf_counter() - start) * 1000
        # Log the route pattern only. Never include the query string or request body.
        route = getattr(request.scope.get("route"), "path", "/static")
        log.info("%s %s %s %.2fms", datetime.now(timezone.utc).isoformat(), route,
                 response.status_code, elapsed)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @api.exception_handler(HTTPException)
    async def http_error(request, exc):
        if exc.status_code == 405:
            return error(405, "READ_ONLY", "该接口仅支持读取")
        return error(exc.status_code, "NOT_FOUND", "找不到请求的资源")

    @api.exception_handler(ValueError)
    async def bad_query(request, exc):
        return error(400, "INVALID_INPUT", str(exc))

    @api.exception_handler(sqlite3.Error)
    async def unavailable(request, exc):
        return error(503, "DB_UNAVAILABLE", "论文库暂时不可用，请稍后重试")

    def params(request):
        query = request.query_params
        if len(query.multi_items()) != len(query):
            raise ValueError("查询参数不可重复")
        return dict(query)

    @api.get("/api/stats")
    def stats():
        return engine.stats(path)

    @api.get("/api/library")
    def library(request: Request):
        return engine.browse(path, params(request))

    @api.get("/api/papers")
    def search(request: Request):
        return engine.search(path, params(request))

    @api.get("/api/search")
    def online_search(request: Request):
        result = federated.search(params(request))
        if not result["successes"]:
            return JSONResponse({
                **result, "code": "UPSTREAM_UNAVAILABLE",
                "message": "学术来源暂时无法连接，请稍后重试。",
            }, status_code=503)
        return result

    @api.get("/api/papers/{paper_id}")
    def paper(paper_id: str):
        if not (paper_id.isascii() and paper_id.isdigit() and len(paper_id) <= 19
                and 0 < int(paper_id) < 2**63):
            raise ValueError("论文 ID 须为有效正整数")
        result = engine.detail(path, int(paper_id))
        if result is None:
            return error(404, "NOT_FOUND", "这篇文献不存在或已被移除")
        return result

    @api.get("/")
    def home():
        return FileResponse(STATIC / "index.html")

    api.mount("/", StaticFiles(directory=STATIC), name="assets")
    return api


app = create_app()
