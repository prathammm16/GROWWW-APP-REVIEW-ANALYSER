# Groww Pulse Dashboard UI

Dark-themed internal dashboard matching the Groww Pulse design mockup. Displays real pulse data from the Python agent (themes, reviews, deliveries).

## Run locally

```bash
cd ui
npm install
npm run dev
```

Open [http://localhost:5173](http://localhost:5173)

## Build

```bash
npm run build
npm run preview
```

## Data

Dashboard content is in `src/data/dashboardData.ts`, seeded from:

- `data/reports/2026-W25/report.json`
- `data/analysis/2026-W25/analysis.json`
- `data/delivery/docs_idempotency.json` and `mail_idempotency.json`

## API (backend)

When running the FastAPI server (`uvicorn pulse.api:app --reload --port 8000`):

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/dashboard` | GET | Dashboard data for UI |
| `/api/generate` | POST | Analyze + render report, append Google Doc, create Gmail draft |
| `/api/export/docx` | GET | Download weekly report as DOCX |

**Generate** in the UI calls `POST /api/generate`. **Export DOCX** calls `GET /api/export/docx`.
