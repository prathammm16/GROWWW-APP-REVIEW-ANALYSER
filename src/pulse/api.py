"""FastAPI backend for the Groww Pulse dashboard UI."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from pulse.config import google_doc_id, load_config, load_dotenv, project_root
from pulse.dashboard_api import build_dashboard
from pulse.delivery.docs import DocsDeliveryError, build_section_link, load_idempotency_record
from pulse.delivery.mail import MailDeliveryError
from pulse.export_docx import docx_filename, export_report_docx
from pulse.generate_pulse import generate_and_deliver
from pulse.iso_week import current_iso_week
from pulse.orchestrator import OrchestrationError
from pulse.paths import ensure_data_dirs
from pulse.rendering.pipeline import RenderError, load_report

load_dotenv()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure runtime data directories exist (Railway volume at ``PULSE_DATA_DIR``)."""
    ensure_data_dirs()
    yield


app = FastAPI(title="Groww Pulse API", version="0.1.0", lifespan=lifespan)

_default_cors = "http://localhost:5173,http://127.0.0.1:5173"
_cors_origins = [
    origin.strip()
    for origin in os.environ.get("CORS_ORIGINS", _default_cors).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

UI_DIST = project_root() / "UI" / "dist"


class GenerateRequest(BaseModel):
    iso_week: str | None = None
    force: bool = False
    force_recompute: bool = False


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/dashboard")
def dashboard(iso_week: str | None = None) -> dict:
    week = iso_week or current_iso_week()
    try:
        return build_dashboard(week)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/generate")
def generate(body: GenerateRequest | None = None) -> dict:
    """
    Generate weekly report (Layer 2) then append Google Doc + Gmail draft.

    Uses cached reviews/analysis when available unless ``force_recompute`` is set.
    """
    req = body or GenerateRequest()
    week = req.iso_week or current_iso_week()
    try:
        result = generate_and_deliver(
            week,
            force=req.force,
            force_recompute=req.force_recompute,
        )
        payload = result.model_dump(mode="json")
        if result.status == "failed":
            detail = "; ".join(result.errors) or "Generate failed"
            raise HTTPException(status_code=400, detail=detail)
        return payload
    except HTTPException:
        raise
    except (OrchestrationError, RenderError, DocsDeliveryError, MailDeliveryError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/doc/link")
def doc_link(iso_week: str | None = Query(default=None)) -> dict:
    """Return the Google Doc URL for the weekly pulse section."""
    week = iso_week or current_iso_week()
    cfg = load_config()
    key = f"{cfg.product}:{week}"
    doc_id = google_doc_id(cfg)

    record = load_idempotency_record(key)
    if (
        record is not None
        and record.section_link
        and (not doc_id or record.document_id == doc_id)
    ):
        return {"iso_week": week, "section_link": record.section_link}

    if not doc_id:
        if record is not None and record.section_link:
            return {"iso_week": week, "section_link": record.section_link}
        raise HTTPException(
            status_code=400,
            detail="Google Doc ID not set — add GOOGLE_DOC_ID to .env",
        ) from None

    section_heading = ""
    if record is not None and record.section_heading.strip() not in ("", "H"):
        section_heading = record.section_heading
    else:
        try:
            report = load_report(week)
            section_heading = report.section_heading
        except FileNotFoundError:
            pass

    link = build_section_link(doc_id, section_heading)
    return {"iso_week": week, "section_link": link}


@app.get("/api/export/docx")
def export_docx(iso_week: str | None = Query(default=None)) -> Response:
    """Export ``report.docx`` for the given ISO week."""
    week = iso_week or current_iso_week()
    try:
        payload, _ = export_report_docx(week, save=True)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=f"No report for {week} — run Generate first",
        ) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    filename = docx_filename(week)
    return Response(
        content=payload,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _resolve_ui_file(relative_path: str) -> FileResponse | None:
    """Return a static file under ``UI/dist`` if it exists and stays in-tree."""
    if not relative_path or relative_path.endswith("/"):
        return None
    ui_root = UI_DIST.resolve()
    candidate = (ui_root / relative_path).resolve()
    if ui_root not in candidate.parents and candidate != ui_root:
        return None
    if candidate.is_file():
        return FileResponse(candidate)
    return None


if UI_DIST.is_dir():
    assets_dir = UI_DIST / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/")
    def spa_index() -> FileResponse:
        return FileResponse(UI_DIST / "index.html")

    @app.get("/{full_path:path}")
    def spa_fallback(full_path: str) -> FileResponse:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        static = _resolve_ui_file(full_path)
        if static is not None:
            return static
        return FileResponse(UI_DIST / "index.html")

