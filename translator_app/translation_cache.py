import hashlib
import json
from pathlib import Path
from typing import Iterable, Optional, Union

from .models import Segment, TermHit, TranslationResult


def translation_cache_key(
    segment: Segment,
    direction: str,
    term_hits: Iterable[TermHit],
    prompt_version: str,
    model: str,
) -> str:
    payload = {
        "text": segment.text,
        "direction": direction,
        "terms": sorted(
            [
                {
                    "source": hit.source,
                    "target": hit.target,
                    "direction": hit.direction,
                }
                for hit in term_hits
                if hit.segment_id == segment.id
            ],
            key=lambda item: (item["source"], item["target"], item["direction"]),
        ),
        "prompt_version": prompt_version,
        "model": model,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class TranslationCache:
    def __init__(self, root: Union[str, Path]):
        self.root = Path(root) / "translations"
        self.root.mkdir(parents=True, exist_ok=True)

    def read(self, key: str, segment_id: str) -> Optional[TranslationResult]:
        path = self._path(key)
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        data["segment_id"] = segment_id
        return TranslationResult(**data)

    def write(self, key: str, result: TranslationResult) -> None:
        if result.raw_status != "ok":
            return
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = result.to_dict()
        data.pop("segment_id", None)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def _path(self, key: str) -> Path:
        return self.root / f"{key}.json"
