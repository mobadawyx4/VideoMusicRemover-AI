"""Main FastAPI application entry point for VideoMusicRemover AI."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router as api_router
from app.core.config import settings
from app.services.job_manager import job_manager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("silenttrack")


async def _periodic_cleanup_loop() -> None:
    """Background task to automatically delete expired job directories."""
    while True:
        try:
            await asyncio.sleep(settings.CLEANUP_INTERVAL_SECONDS)
            removed = job_manager.cleanup_expired_jobs()
            if removed > 0:
                logger.info("Automatically cleaned up %d expired temporary jobs.", removed)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Cleanup loop error: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_dirs()
    cleanup_task = asyncio.create_task(_periodic_cleanup_loop())
    logger.info(
        "%s v%s started (FFmpeg=%s, ModelsDir=%s)",
        settings.APP_NAME,
        settings.APP_VERSION,
        settings.FFMPEG_PATH,
        settings.MODELS_DIR,
    )
    try:
        yield
    finally:
        cleanup_task.cancel()
        try:
            await cleanup_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=(
        "AI-powered Video Background Music Remover that preserves human speech, "
        "dialogue, and natural environmental sounds using TIGER-DnR source separation."
    ),
    lifespan=lifespan,
)

_cors_origins = settings.cors_origins_list
_allow_credentials = settings.CORS_ALLOW_CREDENTIALS
if "*" in _cors_origins and _allow_credentials:
    # Browsers reject wildcard origins combined with credentials. Jobs use a
    # query-string access token, so credentials are not required.
    logger.warning(
        "CORS_ORIGINS contains '*' with credentials enabled; disabling credentials."
    )
    _allow_credentials = False

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=_allow_credentials,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
    expose_headers=["Content-Disposition"],
    max_age=600,
)


@app.middleware("http")
async def add_security_headers(request, call_next):
    """Add conservative browser security headers to every response."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


app.include_router(api_router)


@app.get("/")
async def root():
    """Serve the built SPA when configured (single-container deployment), else API info."""
    dist_dir = settings.frontend_dist_path
    if dist_dir is not None and (dist_dir / "index.html").is_file():
        return FileResponse(dist_dir / "index.html")
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "docs": "/docs",
        "health": "/api/health",
    }


# Single-container deployment: serve the built React app from FastAPI so the
# frontend's relative /api calls stay same-origin. Only enabled when
# FRONTEND_DIST_DIR points at a real build directory; local Vite dev is unchanged.
_frontend_dist = settings.frontend_dist_path
if _frontend_dist is not None:
    _assets_dir = _frontend_dist / "assets"
    if _assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        """Serve static files and fall back to index.html for SPA routes."""
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        index_path = _frontend_dist / "index.html"
        if not index_path.is_file():
            raise HTTPException(status_code=404, detail="Frontend build not found")
        candidate = (_frontend_dist / full_path).resolve()
        if _frontend_dist.resolve() in candidate.parents and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index_path)
