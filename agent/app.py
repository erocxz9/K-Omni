"""The source-run backend (SEC-01): the token-protected agent API and nothing else.

`scripts/start.py` runs `uvicorn agent.app:app`. It replaces `dashboard.app`, which also served the older
control-plane routes without a token. The packaged exe serves the same router through omni_desktop.py.
FastAPI's /docs, /redoc and /openapi.json are switched off: they would be served without the token.
"""
import sqlite3

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from agent import api
from agent.api import router


def create_app() -> FastAPI:
    app = FastAPI(title="OMNI agent API", docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(router)

    @app.exception_handler(sqlite3.DatabaseError)
    def history_error(_request, exc: sqlite3.DatabaseError) -> JSONResponse:
        return JSONResponse({"detail": api.manager.history_failed(exc)}, status_code=503)
    return app


app = create_app()
