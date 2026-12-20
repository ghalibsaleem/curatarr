"""Curatarr application entrypoint: create the FastAPI app, map domain errors to
HTTP responses, wire routers, and serve the frontend.

Run: uvicorn backend.main:app
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .container import scheduler
from .errors import AppError
from .routers import api, auth, xtream


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Start the scheduled auto-sync loop (needs a running event loop, so it can't
    # be started in the composition root).
    scheduler.start()
    yield
    await scheduler.stop()


app = FastAPI(title="Curatarr", lifespan=lifespan)


@app.exception_handler(AppError)
async def _app_error_handler(request: Request, exc: AppError):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status_code)


app.include_router(auth.router)
app.include_router(api.router)
app.include_router(xtream.router)


@app.get("/healthz")
def healthz():
    # Unauthenticated liveness probe for container healthchecks — must stay
    # outside the auth-gated /api router.
    return {"ok": True}


# Frontend files must be revalidated on every load: without Cache-Control,
# browsers cache them heuristically and keep running old JS after an update.
# "no-cache" still allows the cache, but checks the ETag first (cheap 304).
_NO_CACHE = {"Cache-Control": "no-cache"}


class _RevalidatingStaticFiles(StaticFiles):
    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers.update(_NO_CACHE)
        return response


@app.get("/")
def index():
    return FileResponse(os.path.join(settings.frontend_dir, "index.html"), headers=_NO_CACHE)


# Static frontend (must be mounted last so explicit routes take precedence).
app.mount("/", _RevalidatingStaticFiles(directory=settings.frontend_dir), name="static")
