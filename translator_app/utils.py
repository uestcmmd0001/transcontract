"""Minimal utilities for posting translation results back to the orchestrator."""

import logging
import os
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

UPLOAD_API_URL = os.environ.get(
    "UPLOAD_API_URL", "http://192.168.55.66:8086/MiniA/uploadProcessedFile"
)
FINISH_JOB_API_URL = os.environ.get(
    "FINISH_JOB_API_URL", "http://192.168.55.66:8086/MiniA/finishAJob"
)
MARK_PROGRESS_API_URL = os.environ.get(
    "MARK_PROGRESS_API_URL", "http://192.168.55.66:8086/MiniA/markBGProgress"
)
CONVERSION_API_URL = os.environ.get(
    "CONVERSION_API_URL", "http://10.240.200.41:30999/convert"
)


def convert_to_docx(file_path: Path) -> Path:
    """Convert a non-.docx document to .docx via the conversion service.

    Returns the path to a .docx file. If the input is already .docx the same
    path is returned unchanged.
    """
    if file_path.suffix.lower() == ".docx":
        return file_path

    docx_path = file_path.with_suffix(".docx")
    logger.info("Converting %s to docx via %s", file_path.name, CONVERSION_API_URL)
    with open(file_path, "rb") as f:
        files = {"file": (file_path.name, f, "application/octet-stream")}
        resp = requests.post(
            CONVERSION_API_URL,
            params={"target_format": "docx"},
            files=files,
            timeout=180,
        )
        resp.raise_for_status()
    docx_path.write_bytes(resp.content)
    logger.info("Converted to %s (%s bytes)", docx_path.name, docx_path.stat().st_size)
    return docx_path


def upload_result(file_path: Path, task_id: int) -> bool:
    """Upload the translated bilingual .docx back to the external system."""
    try:
        ext = file_path.suffix.lower()
        mime_map = {
            ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ".doc": "application/msword",
            ".pdf": "application/pdf",
            ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        }
        mime_type = mime_map.get(ext, "application/octet-stream")

        logger.info("Uploading file: %s (MIME: %s)", file_path.name, mime_type)
        with open(file_path, "rb") as f:
            files = {"file": (file_path.name, f, mime_type)}
            data = {"id": task_id}
            resp = requests.post(UPLOAD_API_URL, files=files, data=data, timeout=120)
            resp.raise_for_status()
            logger.info("Uploaded result for task %s", task_id)
            return True
    except Exception:
        logger.exception("Error uploading result for task %s", task_id)
        return False


def mark_progress(task_id: int, status_info: str = "正在生成...") -> bool:
    """Report in-progress status back to the orchestrator (call right after job intake)."""
    payload = {"status_info": status_info, "task_id": task_id}
    logger.info("Mark progress payload: %s", payload)
    try:
        resp = requests.post(MARK_PROGRESS_API_URL, json=payload, timeout=30)
        resp.raise_for_status()
        return True
    except Exception:
        logger.exception("Error marking progress for task %s", task_id)
        return False


def notify_finish(task_id: int, result: str = "SUCCESS", status_info: str = "执行完成") -> bool:
    """POST the final job status back to the external orchestrator."""
    payload = {"task_id": task_id, "result": result, "status_info": status_info}
    logger.info("Notify finish payload: %s", payload)
    try:
        resp = requests.post(FINISH_JOB_API_URL, json=payload, timeout=30)
        resp.raise_for_status()
        logger.info("Notified finish for task %s", task_id)
        return True
    except Exception:
        logger.exception("Error notifying finish for task %s", task_id)
        return False
