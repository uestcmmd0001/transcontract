import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from .config import ProviderConfig


@dataclass
class RunInfo:
    run_id: str
    path: Path


class ArtifactStore:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def create_run(self, input_name: str) -> RunInfo:
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S_%f")
        run_id = f"{timestamp}_{Path(input_name).stem}"
        run_path = self.root / run_id
        run_path.mkdir(parents=True, exist_ok=False)
        manifest = {
            "run_id": run_id,
            "input_name": input_name,
            "created_at": timestamp,
            "started_at": _timestamp(),
            "stages": {},
        }
        self._write_manifest(run_id, manifest)
        (run_path / "run.log").write_text("", encoding="utf-8")
        return RunInfo(run_id=run_id, path=run_path)

    def get_run(self, run_id: str) -> RunInfo:
        run_path = self.root / run_id
        if not run_path.exists():
            raise FileNotFoundError(run_id)
        return RunInfo(run_id=run_id, path=run_path)

    def update_stage(self, run_id: str, stage: str, status: str) -> None:
        manifest = self.read_manifest(run_id)
        current = manifest.setdefault("stages", {}).setdefault(stage, {})
        current["status"] = status
        current["updated_at"] = _timestamp()
        if status == "running" and "started_at" not in current:
            current["started_at"] = _timestamp()
        if status in {"done", "failed", "reused"}:
            current["ended_at"] = _timestamp()
            started = current.get("started_at")
            if started:
                current["duration"] = _duration_seconds(started, current["ended_at"])
        self._write_manifest(run_id, manifest)
        self.append_run_log(run_id, f"stage={stage} status={status}")

    def update_stage_metadata(self, run_id: str, stage: str, **metadata) -> None:
        manifest = self.read_manifest(run_id)
        current = manifest.setdefault("stages", {}).setdefault(stage, {})
        current.update(metadata)
        current["updated_at"] = _timestamp()
        self._write_manifest(run_id, manifest)

    def read_json(self, run: RunInfo, relative_path: str):
        path = run.path / relative_path
        if not path.exists():
            raise FileNotFoundError(f"Missing required artifact: {path}")
        return json.loads(path.read_text(encoding="utf-8"))

    def write_json(self, run: RunInfo, relative_path: str, data, stage: str = None) -> None:
        path = run.path / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        if stage:
            self.record_artifact(run.run_id, stage, relative_path, path)

    def read_jsonl(self, run: RunInfo, relative_path: str):
        path = run.path / relative_path
        if not path.exists():
            raise FileNotFoundError(f"Missing required artifact: {path}")
        lines = path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line.strip()]

    def write_jsonl(self, run: RunInfo, relative_path: str, rows, stage: str = None) -> None:
        path = run.path / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        text = "\n".join(json.dumps(row, ensure_ascii=False) for row in rows)
        path.write_text(text + ("\n" if text else ""), encoding="utf-8")
        if stage:
            self.record_artifact(run.run_id, stage, relative_path, path)

    def record_artifact(self, run_id: str, stage: str, relative_path: str, path: Path) -> None:
        manifest = self.read_manifest(run_id)
        stage_data = manifest.setdefault("stages", {}).setdefault(stage, {})
        stage_data["updated_at"] = _timestamp()
        artifacts = stage_data.setdefault("artifacts", [])
        artifact = {"path": relative_path, "sha256": _sha256(path)}
        artifacts[:] = [item for item in artifacts if item.get("path") != relative_path]
        artifacts.append(artifact)
        self._write_manifest(run_id, manifest)
        self.append_run_log(run_id, f"artifact={stage}:{relative_path}")

    def record_provider(self, run_id: str, provider: ProviderConfig) -> None:
        manifest = self.read_manifest(run_id)
        manifest["provider"] = provider.to_safe_dict()
        self._write_manifest(run_id, manifest)
        self.append_run_log(run_id, f"provider={provider.name}:{provider.protocol}")

    def read_manifest(self, run_id: str) -> Dict[str, Any]:
        path = self.root / run_id / "manifest.json"
        return json.loads(path.read_text(encoding="utf-8"))

    def append_run_log(self, run_id: str, message: str) -> None:
        path = self.root / run_id / "run.log"
        line = f"{_timestamp()} {message}"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    def _write_manifest(self, run_id: str, manifest: Dict[str, Any]) -> None:
        path = self.root / run_id / "manifest.json"
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def _timestamp() -> str:
    return datetime.utcnow().isoformat(timespec="seconds") + "Z"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _duration_seconds(started_at: str, ended_at: str) -> float:
    start = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
    end = datetime.fromisoformat(ended_at.replace("Z", "+00:00"))
    return round((end - start).total_seconds(), 3)
