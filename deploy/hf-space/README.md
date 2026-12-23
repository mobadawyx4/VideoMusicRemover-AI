---
title: VideoMusicRemover AI
emoji: 🎵
colorFrom: purple
colorTo: cyan
sdk: docker
app_port: 7860
pinned: false
---

# VideoMusicRemover AI — Public Demo

Remove background music from videos with the **TIGER-DnR** neural audio separation model while keeping speech and environmental sounds.

- **Model:** TIGER-DnR (Speech / Effects / Music) — weights are baked into the image.
- **Runs on:** Free CPU Basic hardware of this Space (2 vCPU).
- **Stack:** FastAPI + PyTorch (CPU) + FFmpeg + React, served from one container on port 7860.

## Public demo limits

| Item | Limit |
|---|---|
| Upload size | 50 MB |
| Video duration | 1 minute (60 s) — free CPU processing can take ~2–3 minutes |
| Concurrency | One job at a time |
| Upload rate | 5 uploads per IP per 10 minutes |
| URL import | Disabled on this demo |
| Default separation mode | Fast (Balanced available; High Quality disabled on shared CPU) |
| Job file retention | Deleted automatically after about 5 minutes (cleanup every 60 s) |

## Privacy

This is **not** local-only processing. Videos you upload are sent to this demo server for processing and deleted automatically after the job lifetime (about 5 minutes), when the job is deleted, or after downloading the final processed video. Do not upload sensitive or private media.

For private/local processing on your own computer, run the project locally:

- GitHub: <https://github.com/mobadawyx4/VideoMusicRemover-AI>

## Verification status

This image was built and run locally on Docker with the same defaults: public-mode
limits, one-job concurrency, URL-import rejection, per-IP rate limiting, job cleanup,
and a completed 60-second CPU job producing a downloadable H.264/AAC MP4. The live
Space should be verified once created with an upload/demo → CPU separation → download
job. Note that creating Docker Spaces on Hugging Face currently requires a paid HF plan;
free CPU Basic hardware itself does not include Docker Space creation on free accounts.

## Credits

- TIGER-DnR model: <https://huggingface.co/JusperLee/TIGER-DnR>
- Project source: <https://github.com/mobadawyx4/VideoMusicRemover-AI>
