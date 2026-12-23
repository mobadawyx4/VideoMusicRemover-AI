"""Tests for env-gated public demo hardening (Hugging Face Space mode)."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.rate_limit import upload_rate_limiter
from app.core.security import resolve_job_dir
from app.main import app
from app.services.demo_service import generate_sample_video
from app.services.job_manager import job_manager


@pytest.fixture()
def public_mode(monkeypatch: pytest.MonkeyPatch):
    upload_rate_limiter.reset()
    monkeypatch.setattr(settings, "PUBLIC_MODE", True)
    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_MB", 50)
    monkeypatch.setattr(settings, "MAX_VIDEO_DURATION_SEC", 60)
    monkeypatch.setattr(settings, "MAX_CONCURRENT_JOBS", 1)
    monkeypatch.setattr(settings, "DEFAULT_SEPARATION_MODE", "fast")
    monkeypatch.setattr(settings, "ALLOWED_SEPARATION_MODES", "fast")
    monkeypatch.setattr(settings, "RATE_LIMIT_MAX_UPLOADS", 5)
    monkeypatch.setattr(settings, "RATE_LIMIT_WINDOW_SECONDS", 600)
    yield
    upload_rate_limiter.reset()


def test_health_reports_public_mode_settings(public_mode) -> None:
    with TestClient(app) as client:
        resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["public_mode"] is True
    assert data["url_import_enabled"] is False
    assert data["max_upload_size_mb"] == 50
    assert data["max_video_duration_sec"] == 60
    assert data["max_concurrent_jobs"] == 1
    assert data["default_separation_mode"] == "fast"
    assert data["allowed_separation_modes"] == ["fast"]


def test_url_import_disabled_in_public_mode(public_mode) -> None:
    with TestClient(app) as client:
        resp = client.post(
            "/api/jobs/from-url",
            json={"url": "https://example.com/video.mp4"},
        )
    assert resp.status_code == 403
    assert "disabled" in resp.json()["detail"].lower()


def test_disallowed_separation_mode_rejected_in_public_mode(public_mode) -> None:
    with TestClient(app) as client:
        resp = client.post(
            "/api/jobs/00000000-0000-4000-8000-000000000000/process",
            json={"separation_mode": "high_quality"},
        )
    assert resp.status_code == 400
    assert "disabled" in resp.json()["detail"].lower()


def test_upload_rate_limit_plain_language(public_mode, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "RATE_LIMIT_MAX_UPLOADS", 1)
    with TestClient(app) as client:
        first = client.post(
            "/api/jobs/upload",
            files={"file": ("bad.txt", b"not a video", "text/plain")},
        )
        assert first.status_code == 400
        second = client.post(
            "/api/jobs/upload",
            files={"file": ("bad.txt", b"not a video", "text/plain")},
        )
        assert second.status_code == 429
        detail = second.json()["detail"].lower()
        assert "limit" in detail and "try again" in detail
        assert "retry-after" in second.headers


def test_public_mode_oversized_upload_rejected(
    public_mode, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_MB", 1)
    with TestClient(app) as client:
        resp = client.post(
            "/api/jobs/upload",
            files={"file": ("big.mp4", b"0" * (1024 * 1024 + 10), "video/mp4")},
        )
    assert resp.status_code == 413
    assert "exceeds maximum allowed size" in resp.json()["detail"].lower()


def test_public_mode_long_video_rejected(
    public_mode, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "MAX_VIDEO_DURATION_SEC", 1)
    clip = tmp_path / "two_seconds.mp4"
    generate_sample_video(clip, duration_sec=2.0)
    with TestClient(app) as client:
        with clip.open("rb") as fh:
            resp = client.post(
                "/api/jobs/upload",
                files={"file": ("two_seconds.mp4", fh, "video/mp4")},
            )
    assert resp.status_code == 400
    assert "duration" in resp.json()["detail"].lower()


def test_public_mode_over_50mb_rejected_at_real_limit(public_mode) -> None:
    payload = b"0" * (51 * 1024 * 1024)
    with TestClient(app) as client:
        resp = client.post(
            "/api/jobs/upload",
            files={"file": ("big.mp4", payload, "video/mp4")},
        )
    assert resp.status_code == 413
    detail = resp.json()["detail"].lower()
    assert "exceeds" in detail and "50 mb" in detail


def test_public_mode_over_60s_rejected_at_real_limit(public_mode, tmp_path: Path) -> None:
    clip = tmp_path / "long_61s.mp4"
    subprocess.run(
        [
            settings.FFMPEG_PATH,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=64x64:r=1:d=61",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=61",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(clip),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    with TestClient(app) as client:
        with clip.open("rb") as fh:
            resp = client.post(
                "/api/jobs/upload",
                files={"file": ("long_61s.mp4", fh, "video/mp4")},
            )
    assert resp.status_code == 400
    detail = resp.json()["detail"].lower()
    assert "duration" in detail and "60" in detail


class _NoopExecutor:
    """Prevent queued jobs from running so concurrency state is deterministic."""

    def submit(self, *args, **kwargs):
        return None


def test_public_mode_rejects_second_concurrent_job(
    public_mode, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(app) as client:
        first = client.post("/api/jobs/demo").json()
        second = client.post("/api/jobs/demo").json()
        monkeypatch.setattr(job_manager, "_executor", _NoopExecutor())

        started = client.post(
            f"/api/jobs/{first['job_id']}/process?token={first['access_token']}",
            json={},
        )
        assert started.status_code == 200
        assert started.json()["status"] == "queued"

        busy = client.post(
            f"/api/jobs/{second['job_id']}/process?token={second['access_token']}",
            json={},
        )
        assert busy.status_code == 429
        detail = busy.json()["detail"].lower()
        assert "busy" in detail and "try again in a few minutes" in detail

        for job in (first, second):
            client.delete(
                f"/api/jobs/{job['job_id']}?token={job['access_token']}"
            )


def test_public_mode_download_removes_job_files(public_mode) -> None:
    with TestClient(app) as client:
        resp = client.post("/api/jobs/demo")
        assert resp.status_code == 201
        job = resp.json()
        job_dir = resolve_job_dir(job["job_id"], must_exist=True)
        # Avoid running the model in this unit test; only the cleanup path matters.
        (job_dir / "processed_video.mp4").write_bytes(b"fake-mp4-data")

        download = client.get(
            f"/api/jobs/{job['job_id']}/media/processed_video"
            f"?token={job['access_token']}&download=true"
        )
        assert download.status_code == 200
        assert download.content == b"fake-mp4-data"
        assert not job_dir.exists()

        missing = client.get(f"/api/jobs/{job['job_id']}?token={job['access_token']}")
        assert missing.status_code == 404


def test_public_mode_expiry_cleanup_removes_orphaned_files(public_mode) -> None:
    with TestClient(app) as client:
        resp = client.post("/api/jobs/demo")
        assert resp.status_code == 201
        job = resp.json()
        job_dir = resolve_job_dir(job["job_id"], must_exist=True)

        with job_manager._lock:
            job_manager._jobs[job["job_id"]].expires_at = time.time() - 1

        removed = job_manager.cleanup_expired_jobs()
        assert removed >= 1
        assert not job_dir.exists()
        assert job["job_id"] not in job_manager._jobs
