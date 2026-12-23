# syntax=docker/dockerfile:1
# Single-container public demo image for Hugging Face Spaces (Docker SDK).
# Builds the React frontend and serves it from FastAPI on port 7860 so the
# frontend's relative /api calls stay same-origin. Local development and the
# split backend/frontend Docker setup in docker/ are unaffected.

FROM node:22-bookworm-slim AS frontend-build

WORKDIR /app/frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./

# Empty value keeps API calls same-origin with the FastAPI server.
ARG VITE_API_BASE_URL=""
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}

RUN npm run build


FROM python:3.12-slim-bookworm AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    HF_HUB_ENABLE_HF_TRANSFER=0

WORKDIR /app

# FFmpeg for media processing, libsndfile for soundfile, libgomp1 for the
# PyTorch CPU runtime, curl for the container health check.
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    libsndfile1 \
    libgomp1 \
    ca-certificates \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt /app/backend/requirements.txt

# CPU-only PyTorch 2.5.1 from the official CPU wheel index (no CUDA libraries).
RUN python -m pip install --upgrade pip \
    && python -m pip install torch==2.5.1 --index-url https://download.pytorch.org/whl/cpu \
    && python -m pip install -r /app/backend/requirements.txt

COPY backend /app/backend
COPY --from=frontend-build /app/frontend/dist /app/frontend_dist

# Hugging Face Spaces run containers as uid 1000. Create a matching user and
# keep all runtime data (model cache + temporary jobs) under /app/data.
RUN groupadd --gid 1000 appuser \
    && useradd --uid 1000 --gid 1000 --create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /app/data/models /app/data/jobs \
    && chown -R appuser:appuser /app

ENV HOME=/home/appuser \
    PYTHONPATH=/app/backend \
    HOST=0.0.0.0 \
    PORT=7860 \
    DATA_DIR=/app/data \
    JOBS_DIR=/app/data/jobs \
    MODELS_DIR=/app/data/models \
    FRONTEND_DIST_DIR=/app/frontend_dist \
    PUBLIC_MODE=true \
    ENABLE_URL_IMPORT=false \
    MAX_UPLOAD_SIZE_MB=50 \
    MAX_VIDEO_DURATION_SEC=60 \
    MAX_CONCURRENT_JOBS=1 \
    JOB_TTL_SECONDS=300 \
    CLEANUP_INTERVAL_SECONDS=60 \
    RATE_LIMIT_MAX_UPLOADS=5 \
    RATE_LIMIT_WINDOW_SECONDS=600 \
    ENFORCE_JOB_TOKENS=true \
    DEFAULT_SEPARATION_MODE=fast \
    ALLOWED_SEPARATION_MODES=fast,balanced \
    TORCH_NUM_THREADS=2

USER appuser

# Bake the ~17 MB TIGER-DnR weights into the image using the same Hugging Face
# cache layout the app looks for, so the first public request does not wait on
# (or depend on) a model download.
RUN python - <<'PY'
from huggingface_hub import snapshot_download

path = snapshot_download(
    repo_id="JusperLee/TIGER-DnR",
    cache_dir="/app/data/models",
)
print(f"Baked model snapshot at {path}")
PY

EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${PORT:-7860}/api/health" || exit 1

CMD ["sh", "-c", "exec uvicorn app.main:app --host ${HOST:-0.0.0.0} --port ${PORT:-7860} --proxy-headers"]
