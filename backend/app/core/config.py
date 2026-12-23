"""Application configuration for VideoMusicRemover AI backend."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Optional, Set

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROOT = Path(__file__).resolve().parents[2]


def _resolve_binary(name: str, env_var: str) -> str:
    """Resolve binary path from environment variable, bundled tools dir, or PATH."""
    explicit = os.environ.get(env_var)
    if explicit and Path(explicit).is_file():
        return str(Path(explicit).resolve())

    # Check Windows .exe as well as POSIX binary name inside tools/ffmpeg.
    # Only accept the binary form that matches the current platform so a
    # Linux ELF or a Windows .exe copied into tools/ffmpeg is never executed
    # on the wrong operating system.
    for candidate_name in (name, f"{name}.exe"):
        is_windows_binary = candidate_name.lower().endswith(".exe")
        if os.name == "nt" and not is_windows_binary:
            continue
        if os.name != "nt" and is_windows_binary:
            continue
        bundled = PROJECT_ROOT / "tools" / "ffmpeg" / candidate_name
        if bundled.is_file():
            return str(bundled.resolve())

    found = shutil.which(name)
    if found:
        return found

    return str(PROJECT_ROOT / "tools" / "ffmpeg" / name)


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "VideoMusicRemover AI"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False

    # Network & Localhost Security Settings (localhost by default)
    HOST: str = "127.0.0.1"
    PORT: int = 8000
    FRONTEND_HOST: str = "127.0.0.1"
    FRONTEND_PORT: int = 5173
    ENABLE_LAN_ACCESS: bool = False

    # CORS settings.
    # Accepts either a comma-separated string or a JSON array in the environment.
    # Example: CORS_ORIGINS="https://app.example.com,https://www.example.com"
    CORS_ORIGINS: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:4173,http://127.0.0.1:4173,"
        "http://localhost:3000,http://127.0.0.1:3000"
    )
    # Job access tokens are enforced for every status/process/remix/delete request.
    # Only disable this for trusted single-user local development.
    CORS_ALLOW_CREDENTIALS: bool = False
    ENFORCE_JOB_TOKENS: bool = True

    # Upload and processing limits (configurable via env vars)
    MAX_UPLOAD_SIZE_MB: int = 500
    MAX_VIDEO_DURATION_SEC: int = 1800  # 30 minutes default max duration
    ALLOWED_EXTENSIONS: Set[str] = Field(
        default_factory=lambda: {".mp4", ".mov", ".mkv", ".webm"}
    )

    # Storage paths
    DATA_DIR: Path = Field(default_factory=lambda: PROJECT_ROOT / "data")
    JOBS_DIR: Path = Field(default_factory=lambda: PROJECT_ROOT / "data" / "jobs")
    MODELS_DIR: Path = Field(default_factory=lambda: PROJECT_ROOT / "data" / "models")
    MIN_DISK_SPACE_MB: int = 300

    # Automatic temporary file cleanup
    JOB_TTL_SECONDS: int = 3600  # 1 hour retention by default
    CLEANUP_INTERVAL_SECONDS: int = 300  # Check every 5 minutes

    # Concurrency guard. Each active job can use significant CPU and RAM, so
    # reject new processing requests once this many jobs are queued/running.
    MAX_CONCURRENT_JOBS: int = 2

    # Public demo mode (opt-in, set by the Hugging Face Space image only).
    # Local defaults above stay unchanged unless these env vars are enabled.
    PUBLIC_MODE: bool = False
    ENABLE_URL_IMPORT: bool = True
    ALLOWED_SEPARATION_MODES: str = "fast,balanced,high_quality"
    # Simple in-memory per-IP upload rate limit (active when PUBLIC_MODE=true).
    RATE_LIMIT_MAX_UPLOADS: int = 5
    RATE_LIMIT_WINDOW_SECONDS: int = 600
    # Optional built frontend directory served by FastAPI (single-container deploy).
    FRONTEND_DIST_DIR: Optional[Path] = None

    # AI Model configuration
    MODEL_REPO_ID: str = "JusperLee/TIGER-DnR"
    DEFAULT_SEPARATION_MODE: str = "balanced"  # "fast", "balanced", "high_quality"
    DEFAULT_MUSIC_REMOVAL_STRENGTH: float = 1.0  # 0.0 (keep all music) to 1.0 (remove all music)
    DEFAULT_SPEECH_GAIN: float = 1.0
    DEFAULT_EFFECTS_GAIN: float = 1.0
    TORCH_NUM_THREADS: int = Field(
        default_factory=lambda: max(1, (os.cpu_count() or 4))
    )

    # Media tools
    FFMPEG_PATH: str = Field(
        default_factory=lambda: _resolve_binary("ffmpeg", "FFMPEG_PATH")
    )
    FFPROBE_PATH: str = Field(
        default_factory=lambda: _resolve_binary("ffprobe", "FFPROBE_PATH")
    )

    @property
    def effective_backend_host(self) -> str:
        return "0.0.0.0" if self.ENABLE_LAN_ACCESS else self.HOST

    @property
    def effective_frontend_host(self) -> str:
        return "0.0.0.0" if self.ENABLE_LAN_ACCESS else self.FRONTEND_HOST

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse CORS origins from a JSON array or comma-separated environment value."""
        raw = (self.CORS_ORIGINS or "").strip()
        if not raw:
            return []
        if raw.startswith("["):
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, list):
                return [str(item).strip().rstrip("/") for item in parsed if str(item).strip()]
        return [
            item.strip().strip("\"'").rstrip("/")
            for item in raw.split(",")
            if item.strip().strip("\"'")
        ]

    @property
    def max_upload_size_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    @property
    def max_concurrent_jobs(self) -> int:
        return max(1, int(self.MAX_CONCURRENT_JOBS))

    @property
    def url_import_enabled(self) -> bool:
        return (not self.PUBLIC_MODE) and self.ENABLE_URL_IMPORT

    @property
    def allowed_separation_modes_list(self) -> list[str]:
        valid = ("fast", "balanced", "high_quality")
        raw = (self.ALLOWED_SEPARATION_MODES or "").strip()
        if raw.startswith("["):
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, list):
                raw = ",".join(str(item) for item in parsed)
        selected = [item.strip().lower() for item in raw.split(",") if item.strip()]
        allowed = [mode for mode in valid if mode in selected]
        return allowed or ["fast"]

    @property
    def effective_default_separation_mode(self) -> str:
        requested = (self.DEFAULT_SEPARATION_MODE or "").strip().lower()
        allowed = self.allowed_separation_modes_list
        if requested in allowed:
            return requested
        return allowed[0]

    @property
    def frontend_dist_path(self) -> Optional[Path]:
        if self.FRONTEND_DIST_DIR is None:
            return None
        path = Path(self.FRONTEND_DIST_DIR)
        return path if path.is_dir() else None

    def ensure_dirs(self) -> None:
        self.DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.JOBS_DIR.mkdir(parents=True, exist_ok=True)
        self.MODELS_DIR.mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.ensure_dirs()
