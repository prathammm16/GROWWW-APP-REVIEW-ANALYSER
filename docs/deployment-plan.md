# Groww Pulse — Railway Deployment Plan

Deploy the **Groww App Review Analyser** (Python pulse agent + React dashboard) as a single Railway web service. Google Docs and Gmail delivery continue to go through the **separate hosted MCP server** ([GROWWW-APP-MCP-SERVER](https://github.com/prathammm16/GROWWW-APP-MCP-SERVER)), which should already be running on Railway.

---

## 1. What you are deploying

| Component | Local dev | Production (Railway) |
|-----------|-----------|----------------------|
| React UI (`UI/`) | Vite dev server `:5173` | Static files built into `UI/dist/` |
| FastAPI API (`src/pulse/api.py`) | Uvicorn `:8000` | Same process, binds `$PORT` |
| Pulse agent (ingest, embed, LLM, render) | CLI + API | Triggered via **Generate** or `POST /api/generate` |
| Runtime data (`data/`) | Local disk | **Railway Volume** (required) |
| Google Docs + Gmail | Railway MCP | Same MCP URL + API key |

```mermaid
flowchart LR
    subgraph railway_pulse["Railway — Pulse App (this repo)"]
        UI["React UI\n(static)"]
        API["FastAPI\n/api/*"]
        AGENT["Pulse agent\nembeddings + Groq"]
        VOL[("Volume\n/data")]
    end

    subgraph railway_mcp["Railway — MCP Server (existing)"]
        MCP["Docs + Gmail tools"]
    end

    subgraph external["External"]
        PLAY["Google Play"]
        GROQ["Groq API"]
        GDOCS["Google Doc"]
        GMAIL["Gmail drafts"]
    end

    Browser --> UI
    UI --> API
    API --> AGENT
    AGENT --> VOL
    AGENT --> PLAY
    AGENT --> GROQ
    AGENT --> MCP
    MCP --> GDOCS
    MCP --> GMAIL
```

---

## 2. Prerequisites

Before deploying this repo:

1. **MCP server live** — `GET https://<your-mcp-host>/health` returns `{"status":"ok"}`.
2. **Groq API key** — for LLM theme summarization (`GROQ_API_KEY`).
3. **Google Doc created** — copy Doc ID from  
   `https://docs.google.com/document/d/<DOC_ID>/edit` → `GOOGLE_DOC_ID`.
4. **MCP API key aligned** — `PULSE_MCP_API_KEY` on this service must match `API_KEY` on the MCP server.
5. **Gmail recipient** — `PULSE_EMAIL_TO` set to the inbox that should receive drafts.
6. **GitHub repo** — push this project; connect it to Railway.

---

## 3. Recommended Railway topology

### Option A — Single service (recommended)

One Railway service serves **both** the dashboard and API on the same public URL. No CORS issues; the UI calls `/api/...` on the same origin.

| Setting | Value |
|---------|--------|
| Service type | Web |
| Root directory | `/` (repo root) |
| Builder | **Dockerfile** (recommended) or Nixpacks with custom build |
| Health check | `GET /api/health` |
| RAM | **≥ 2 GB** (4 GB safer — `sentence-transformers` + PyTorch) |
| Volume | Mount at `/data` |

### Option B — Two services (optional)

| Service | Purpose |
|---------|---------|
| Pulse API | FastAPI only |
| Pulse UI | Static site (or second Dockerfile) |

Requires CORS updates in `src/pulse/api.py` and a `VITE_API_URL` (or similar) in the UI. Option A is simpler.

---

## 4. Pre-deploy code changes (required)

The repo is ready for local dev (UI proxy → `:8000`) but needs small production tweaks.

### 4.1 Serve the built UI from FastAPI

Add static file serving to `src/pulse/api.py` **after** all `/api/*` routes:

```python
from pathlib import Path
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from pulse.config import project_root

UI_DIST = project_root() / "UI" / "dist"

if UI_DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=UI_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}")
    def spa_fallback(full_path: str):
        # Let /api routes handle themselves; serve index.html for client routes
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404)
        candidate = UI_DIST / full_path
        if candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(UI_DIST / "index.html")
```

### 4.2 Bind to Railway `PORT`

Railway injects `PORT`. Start command:

```bash
uvicorn pulse.api:app --host 0.0.0.0 --port ${PORT:-8000}
```

### 4.3 CORS (only if UI and API are on different domains)

If using Option B, set allowed origins from env:

```python
import os

origins = os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")
app.add_middleware(CORSMiddleware, allow_origins=origins, ...)
```

Option A (same domain) does not need CORS changes.

### 4.4 Persist data on a volume

Set on Railway:

```env
PULSE_DATA_DIR=/data
```

Mount a Railway Volume at `/data`. Without this, reports, idempotency keys, and review caches are **lost on every redeploy**.

---

## 5. Dockerfile (recommended)

Create `Dockerfile` at the repo root:

```dockerfile
# --- Build React UI ---
FROM node:20-bookworm-slim AS ui
WORKDIR /app/UI
COPY UI/package.json UI/package-lock.json ./
RUN npm ci
COPY UI/ ./
RUN npm run build

# --- Python runtime ---
FROM python:3.11-bookworm-slim
WORKDIR /app

# System deps for numpy / sklearn / hdbscan wheels
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src/ ./src/
COPY config/ ./config/
COPY --from=ui /app/UI/dist ./UI/dist

RUN pip install --no-cache-dir -e ".[ui]"

ENV PYTHONUNBUFFERED=1
ENV PULSE_DATA_DIR=/data
# Cache Hugging Face embedding model on the volume
ENV HF_HOME=/data/.cache/huggingface
ENV TRANSFORMERS_CACHE=/data/.cache/huggingface

EXPOSE 8000
CMD ["sh", "-c", "uvicorn pulse.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
```

Add `.dockerignore`:

```
.venv
venv
__pycache__
.pytest_cache
data
UI/node_modules
UI/dist
.env
.git
```

---

## 6. Railway setup (step-by-step)

### Step 1 — Create project

1. [Railway](https://railway.app) → **New Project** → **Deploy from GitHub repo**.
2. Select `GROWWW-APP-REVIEW-ANALYSER`.
3. Set builder to **Dockerfile** (if using Section 5).

### Step 2 — Add a volume

1. Service → **Volumes** → **Add Volume**.
2. Mount path: `/data`.
3. Set variable: `PULSE_DATA_DIR=/data`.

First cold start will download the embedding model (`BAAI/bge-small-en-v1.5`) into the volume cache (~100 MB). Allow a few extra minutes.

### Step 3 — Environment variables

Set these in Railway → **Variables** (never commit real values):

| Variable | Required | Example / notes |
|----------|----------|-----------------|
| `GROQ_API_KEY` | Yes | Groq console API key |
| `GOOGLE_DOC_ID` | Yes | From Google Doc URL |
| `PULSE_MCP_URL` | Yes | `https://web-production-42048.up.railway.app` (or your MCP host) |
| `PULSE_MCP_API_KEY` | Yes | Must match MCP server `API_KEY` |
| `PULSE_EMAIL_TO` | Yes | `you@gmail.com` or comma-separated list |
| `PULSE_EMAIL_MODE` | No | `draft` (default, safe) or `send` |
| `PULSE_DATA_DIR` | Yes | `/data` |
| `PULSE_CONFIG_PATH` | No | Default `config/groww.yaml` in image is fine |
| `HF_HOME` | Recommended | `/data/.cache/huggingface` |
| `PORT` | Auto | Injected by Railway — do not override |

Optional tuning (defaults in `config/groww.yaml`):

| Variable | Purpose |
|----------|---------|
| `PULSE_MAIL_RECIPIENTS` | Legacy alias for `PULSE_EMAIL_TO` |

### Step 4 — Resource limits

| Resource | Minimum | Recommended |
|----------|---------|-------------|
| Memory | 2 GB | 4 GB |
| CPU | 1 vCPU | 2 vCPU |
| Disk (volume) | 1 GB | 5 GB+ (reviews + embeddings grow weekly) |

`POST /api/generate` with full recompute is the heaviest path (embeddings + Groq). Monitor Railway metrics after first run.

### Step 5 — Health check

| Path | Expected |
|------|----------|
| `GET /api/health` | `{"status":"ok"}` |

### Step 6 — Deploy

Push to the connected branch (or **Deploy** in Railway). Watch build logs:

1. `npm run build` succeeds → `UI/dist/` present.
2. `pip install -e ".[ui]"` succeeds.
3. Container starts; health check passes.

---

## 7. Post-deploy verification

Run through this checklist on your public Railway URL (`https://<service>.up.railway.app`):

| # | Check | How |
|---|--------|-----|
| 1 | UI loads | Open `/` — dashboard renders |
| 2 | API health | `curl https://<host>/api/health` |
| 3 | Dashboard data | `GET /api/dashboard` returns JSON |
| 4 | MCP reachable | From Railway logs or local: `pulse mcp-health` with same env |
| 5 | Generate once | Click **Generate** → toast: *Draft generated successfully.* |
| 6 | Google Doc | **Go to Report** opens the correct doc |
| 7 | Gmail draft | Check drafts folder for `PULSE_EMAIL_TO` |
| 8 | Volume persistence | Redeploy service → previous week’s data still in dashboard |

### Smoke-test API (optional)

```bash
curl -s https://<host>/api/health
curl -s "https://<host>/api/dashboard?iso_week=2026-W25"
curl -s -X POST https://<host>/api/generate \
  -H "Content-Type: application/json" \
  -d '{"iso_week":"2026-W25"}'
```

---

## 8. Weekly automation (optional)

The dashboard **Generate** button runs the full pipeline manually. For a scheduled Monday pulse:

| Approach | Notes |
|----------|--------|
| **GitHub Actions cron** | Scheduled workflow `curl -X POST …/api/generate` |
| **Railway cron service** | Second lightweight service on a schedule |
| **External cron** (e.g. cron-job.org) | Hit `/api/generate` with a shared secret (add auth first) |

**Security:** `/api/generate` is currently unauthenticated. Before exposing a public cron URL, add an API key header check or restrict to Railway private networking.

---

## 9. Relationship to the MCP server

This app and the MCP server are **two separate Railway services**:

| | Pulse app (this repo) | MCP server |
|--|----------------------|------------|
| Repo | GROWWW-APP-REVIEW-ANALYSER | GROWWW-APP-MCP-SERVER |
| Holds Google OAuth | No | Yes |
| Calls Groq / Play Store | Yes | No |
| Endpoints used | — | `/health`, `/append_to_doc`, `/create_email_draft` |

Keep `PULSE_MCP_API_KEY` in sync with the MCP server’s `API_KEY`. If you redeploy the MCP server to a new URL, update `PULSE_MCP_URL` (and `config/mcp.json` if not overridden by env).

---

## 10. Troubleshooting

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| Build fails on `npm run build` | Missing `UI/package-lock.json` or TS error | Fix locally with `cd UI && npm run build` |
| Container OOM on Generate | Embedding model + PyTorch | Increase RAM to 4 GB |
| `append_to_doc unauthorized` | MCP key mismatch | Align `PULSE_MCP_API_KEY` with MCP `API_KEY` |
| Google Doc “file does not exist” | Wrong `GOOGLE_DOC_ID` or stale idempotency | Fix `.env` / Railway var; check `data/delivery/docs_idempotency.json` on volume |
| Dashboard empty after redeploy | No volume | Add volume + `PULSE_DATA_DIR=/data` |
| UI 404 on refresh | SPA not configured | Apply Section 4.1 static fallback |
| Slow first Generate | Model download | Normal; subsequent runs use volume cache |
| `Doc + Gmail delivery did not run` | Missing `GOOGLE_DOC_ID` or MCP vars | Set all delivery env vars |

---

## 11. Deployment checklist (copy-paste)

```
[ ] MCP server healthy on Railway
[ ] Dockerfile + .dockerignore committed
[ ] api.py serves UI/dist in production
[ ] Railway service connected to GitHub
[ ] Volume mounted at /data, PULSE_DATA_DIR=/data
[ ] GROQ_API_KEY set
[ ] GOOGLE_DOC_ID set
[ ] PULSE_MCP_URL + PULSE_MCP_API_KEY set
[ ] PULSE_EMAIL_TO set
[ ] PULSE_EMAIL_MODE=draft
[ ] RAM ≥ 2 GB
[ ] Health check /api/health green
[ ] Generate + Go to Report tested on production URL
[ ] (Optional) Weekly cron + auth for /api/generate
```

---

## 12. Local parity before Railway

Verify production-like behavior locally:

```bash
# Terminal 1 — build UI + run API on one port
cd UI && npm ci && npm run build && cd ..
pip install -e ".[ui]"
uvicorn pulse.api:app --host 0.0.0.0 --port 8000

# Open http://localhost:8000 (after static serving is added)
curl http://localhost:8000/api/health
```

---

## Related docs

- [architecture.md](./architecture.md) — system design and MCP contract
- [implementation-plan.md](./implementation-plan.md) — feature phases
- [UI/README.md](../UI/README.md) — dashboard API endpoints
- [.env.example](../.env.example) — environment variable template
