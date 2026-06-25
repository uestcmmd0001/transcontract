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
