import hashlib
import json
from pathlib import Path
from typing import Iterable, List, Optional, Union

from .models import IntermediateTranslation, Segment, TermCorrection, TermHit, TranslationResult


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


def posterior_pass1_cache_key(
    segment: Segment,
    direction: str,
    prompt_version: str,
    model: str,
) -> str:
    """Pass 1 缓存 key：不含词表信息，词表变更不会使缓存失效。"""
    payload = {
        "text": segment.text,
        "direction": direction,
        "prompt_version": prompt_version,
        "model": model,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def posterior_pass2_cache_key(
    intermediate_text: str,
    corrections: List[TermCorrection],
    prompt_version: str,
    model: str,
) -> str:
    """Pass 2 缓存 key：以中间译文 + 修订需求为基础，词表变更时才失效。"""
    sorted_corrections = sorted(
        [{"source": c.source_term, "required": c.glossary_target} for c in corrections],
        key=lambda x: (x["source"], x["required"]),
    )
    payload = {
        "intermediate_text": intermediate_text,
        "corrections": sorted_corrections,
        "prompt_version": prompt_version,
        "model": model,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class TranslationCache:
    def __init__(self, root: Union[str, Path], namespace: str = "translations"):
        self.root = Path(root) / namespace
        self.root.mkdir(parents=True, exist_ok=True)

    def read(self, key: str, segment_id: str) -> Optional[TranslationResult]:
        path = self._path(key)
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        data["segment_id"] = segment_id
        # 过滤掉 TranslationResult 不认识的字段（如 IntermediateTranslation 写入的 term_map）
        known = {"segment_id", "text", "provider", "model", "raw_status", "error"}
        filtered = {k: v for k, v in data.items() if k in known}
        return TranslationResult(**filtered)

    def read_intermediate(self, key: str, segment_id: str) -> Optional[IntermediateTranslation]:
        path = self._path(key)
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        data["segment_id"] = segment_id
        known = {"segment_id", "text", "provider", "model", "raw_status", "error", "term_map"}
        filtered = {k: v for k, v in data.items() if k in known}
        term_map = filtered.get("term_map", {})
        if not isinstance(term_map, dict):
            filtered["term_map"] = {}
        return IntermediateTranslation(**filtered)

    def write(self, key: str, result: TranslationResult) -> None:
        if result.raw_status != "ok":
            return
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = result.to_dict()
        data.pop("segment_id", None)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def write_actions(self, key: str, actions: list) -> None:
        path = self._actions_path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(actions, ensure_ascii=False, indent=2), encoding="utf-8")

    def read_actions(self, key: str) -> Optional[list]:
        path = self._actions_path(key)
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def _path(self, key: str) -> Path:
        return self.root / f"{key}.json"

    def _actions_path(self, key: str) -> Path:
        return self.root / f"{key}.actions.json"
