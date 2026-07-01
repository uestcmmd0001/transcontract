"""HTTP API for the Transcontract bilingual DOCX translator.

Wraps the synchronous CLI pipeline in a background job model:

  POST /jobs                      upload input.docx + glossary.xlsx, start a run
  GET  /jobs                      list known jobs
  GET  /jobs/{run_id}             job status (from the run manifest)
  GET  /jobs/{run_id}/artifacts   list downloadable artifacts
  GET  /jobs/{run_id}/download    download an artifact (default: bilingual.docx)
  GET  /health                    liveness probe

Run with:  python run_api.py   (or: uvicorn translator_app.api:app)
"""

import logging
import tempfile
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .artifacts import ArtifactStore
from .config import load_config
from .pipeline import run_pipeline
from . import utils as api_utils

logger = logging.getLogger(__name__)

load_dotenv()  # load .env into os.environ before config reads it

PROVIDERS = ["qwen", "openai", "claudecode", "mock"]
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
SUPPORTED_INPUT_EXTS = (".docx", ".doc", ".wps", ".odt", ".rtf")

app = FastAPI(title="Transcontract Translator API", version="1.0.0")

_config = load_config()
RUNS_DIR = Path(_config.runs_dir)
UPLOAD_DIR = Path(tempfile.gettempdir()) / "transcontract_uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

_executor = ThreadPoolExecutor(max_workers=2)
_jobs: Dict[str, Dict[str, str]] = {}
_jobs_lock = threading.Lock()


# ── Pydantic models ────────────────────────────────────────────────────────

class TranslateRequest(BaseModel):
    task_id: int
    doc_url: str


# ── job helpers ────────────────────────────────────────────────────────────

def _set_job(run_id: str, **fields) -> None:
    with _jobs_lock:
        _jobs.setdefault(run_id, {"run_id": run_id}).update(fields)


def _get_job(run_id: str) -> Optional[Dict[str, str]]:
    with _jobs_lock:
        job = _jobs.get(run_id)
        return dict(job) if job else None


def _run_job(run_id: str, input_path: Path, glossary_path: Path,
             output_path: Path, provider: str, protocol: Optional[str], term_mode: str = "prior") -> None:
    _set_job(run_id, status="running")
    try:
        input_path = api_utils.convert_to_docx(input_path)
        run = run_pipeline(
            input_docx=input_path,
            glossary_xlsx=glossary_path,
            output_docx=output_path,
            provider=provider,
            protocol=protocol,
            runs_dir=str(RUNS_DIR),
            term_mode=term_mode,
            progress_callback=lambda status_info: _set_job(run_id, progress=status_info),
        )
        _set_job(run_id, status="done", real_run_id=run.run_id)
    except Exception as exc:  # surface failure to the client without crashing the server
        _set_job(run_id, status="failed", error=f"{type(exc).__name__}: {exc}")


def _save_upload(upload: UploadFile, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("wb") as handle:
        while chunk := upload.file.read(1024 * 1024):
            handle.write(chunk)


# ── URL-based translation task ─────────────────────────────────────────────

def _run_translation_task(request_data: TranslateRequest) -> None:
    """Background task: download docx from URL → translate → upload → notify."""
    task_id = request_data.task_id
    doc_url = request_data.doc_url

    job_id = str(task_id)
    _set_job(job_id, status="running")

    try:
        logger.info("Starting translation task %s", task_id)

        # 1. Download the source docx from the URL
        download_dir = Path("downloaded_files") / str(task_id)
        download_dir.mkdir(parents=True, exist_ok=True)

        import requests as req
        from urllib.parse import unquote, urlparse

        resp = req.get(doc_url, stream=True, timeout=120)
        resp.raise_for_status()

        # Derive filename from Content-Disposition or URL path
        filename = None
        cd = resp.headers.get("content-disposition")
        if cd:
            import re
            fname_match = re.findall(r"filename\*=(?:UTF-8|utf-8)''([^;]+)", cd, re.IGNORECASE)
            if fname_match:
                filename = unquote(fname_match[0].strip())
            else:
                fname_match = re.findall(r'filename="([^"]+)"', cd)
                if fname_match:
                    filename = unquote(fname_match[0].strip())
        if not filename:
            filename = unquote(Path(urlparse(doc_url).path).name) or f"doc_{task_id}.docx"

        doc_path = download_dir / filename
        with open(doc_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                f.write(chunk)

        logger.info("Downloaded document: %s (%s bytes)", doc_path.name, doc_path.stat().st_size)

        # 1b. Convert to .docx if needed (e.g. legacy .doc) via the conversion service
        doc_path = api_utils.convert_to_docx(doc_path)

        # 2. Run the translation pipeline with the project's default glossary
        output_dir = Path("output") / str(task_id)
        output_dir.mkdir(parents=True, exist_ok=True)
        output_docx = output_dir / f"bilingual_{task_id}.docx"

        # Use the project's built-in glossary (no external glossary provided)
        default_glossary = Path(__file__).parent.parent / "炼铁与储运专业词汇_整理版.xlsx"
        if not default_glossary.exists():
            default_glossary = Path("炼铁与储运专业词汇_整理版.xlsx")

        run = run_pipeline(
            input_docx=doc_path,
            glossary_xlsx=default_glossary,
            output_docx=output_docx,
            provider=_config.default_provider,
            protocol=None,
            runs_dir=str(RUNS_DIR),
            progress_callback=lambda status_info: api_utils.mark_progress(task_id, status_info),
        )
        _set_job(job_id, status="done", real_run_id=run.run_id)

        # 3. Upload the bilingual result
        if output_docx.exists():
            api_utils.upload_result(output_docx, task_id)

        # 4. Notify the external orchestrator
        api_utils.notify_finish(task_id, result="SUCCESS", status_info="翻译完成")

    except Exception as exc:
        error_msg = f"{type(exc).__name__}: {exc}"
        logger.exception("Translation task %s failed", task_id)
        _set_job(job_id, status="failed", error=error_msg)
        api_utils.notify_finish(task_id, result="ERROR", status_info=error_msg)


# ── Endpoints ──────────────────────────────────────────────────────────────


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.post("/jobs", status_code=202)
async def create_job(
    input_file: UploadFile = File(..., description="Source document (.docx/.doc/.wps/.odt/.rtf)"),
    glossary_file: UploadFile = File(..., description="Glossary .xlsx"),
    provider: str = Form("mock"),
    protocol: Optional[str] = Form(None),
    term_mode: str = Form("prior"),
) -> Dict[str, str]:
    if provider not in PROVIDERS:
        raise HTTPException(400, f"provider must be one of {PROVIDERS}")
    if term_mode not in {"prior", "posterior"}:
        raise HTTPException(400, "term_mode must be prior or posterior")
    if not (input_file.filename or "").lower().endswith(SUPPORTED_INPUT_EXTS):
        raise HTTPException(400, f"input_file must be one of {SUPPORTED_INPUT_EXTS}")
    if not (glossary_file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(400, "glossary_file must be an .xlsx")

    job_id = f"job_{uuid.uuid4().hex[:12]}"
    work_dir = UPLOAD_DIR / job_id
    input_path = work_dir / Path(input_file.filename).name
    glossary_path = work_dir / Path(glossary_file.filename).name
    output_path = work_dir / "bilingual.docx"

    _save_upload(input_file, input_path)
    _save_upload(glossary_file, glossary_path)

    _set_job(job_id, status="queued", provider=provider, term_mode=term_mode)
    _executor.submit(_run_job, job_id, input_path, glossary_path,
                     output_path, provider, protocol, term_mode)
    return {"run_id": job_id, "status": "queued"}


@app.get("/jobs")
def list_jobs() -> Dict[str, list]:
    with _jobs_lock:
        return {"jobs": [dict(job) for job in _jobs.values()]}


@app.get("/jobs/{run_id}")
def job_status(run_id: str) -> Dict:
    job = _get_job(run_id)
    if job is None:
        raise HTTPException(404, "unknown run_id")
    real_run_id = job.get("real_run_id")
    if real_run_id:
        try:
            manifest = ArtifactStore(RUNS_DIR).read_manifest(real_run_id)
            job["stages"] = manifest.get("stages", {})
        except FileNotFoundError:
            pass
    return job


def _output_dir(run_id: str) -> Path:
    job = _get_job(run_id)
    if job is None:
        raise HTTPException(404, "unknown run_id")
    real_run_id = job.get("real_run_id")
    if not real_run_id:
        raise HTTPException(409, f"job not finished (status={job.get('status')})")
    return RUNS_DIR / real_run_id / "07_output"


@app.get("/jobs/{run_id}/artifacts")
def list_artifacts(run_id: str) -> Dict[str, list]:
    out_dir = _output_dir(run_id)
    if not out_dir.exists():
        return {"artifacts": []}
    return {"artifacts": sorted(p.name for p in out_dir.iterdir() if p.is_file())}


@app.get("/jobs/{run_id}/download")
def download(run_id: str, name: str = "bilingual.docx") -> FileResponse:
    safe_name = Path(name).name  # prevent path traversal
    target = _output_dir(run_id) / safe_name
    if not target.exists():
        raise HTTPException(404, f"artifact not found: {safe_name}")
    media_type = DOCX_MIME if safe_name.endswith(".docx") else "application/octet-stream"
    return FileResponse(target, filename=safe_name, media_type=media_type)


# ── URL-based translation endpoint ─────────────────────────────────────────

@app.post("/process_translation")
@app.post("/process_translation/")
async def process_translation(request: TranslateRequest) -> Dict[str, object]:
    """Receive task_id + doc_url, download the docx, translate, post result back."""
    existing = _get_job(str(request.task_id))
    if existing and existing.get("status") not in ("failed",):
        raise HTTPException(409, f"task {request.task_id} already in progress")

    api_utils.mark_progress(request.task_id, "正在生成...")
    _executor.submit(_run_translation_task, request)
    return {
        "message": "Translation task received and started",
        "task_id": request.task_id,
    }
