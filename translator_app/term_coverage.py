from typing import Iterable, List

from .models import Segment
from .term_policy import SoftTermHit


COMPOUND_PREFIX_CHARS = 2


def find_compound_coverage_gaps(segments: Iterable[Segment], soft_terms: Iterable[SoftTermHit]) -> List[dict]:
    segment_by_id = {segment.id: segment for segment in segments}
    gaps: List[dict] = []
    seen = set()
    for hit in soft_terms:
        if hit.policy_reason != "short_source_generic_target":
            continue
        segment = segment_by_id.get(hit.segment_id)
        if segment is None:
            continue
        phrase = _compound_phrase(segment.text, hit.start, hit.end)
        if not phrase or phrase == hit.source:
            continue
        key = (hit.segment_id, phrase, hit.source)
        if key in seen:
            continue
        seen.add(key)
        gaps.append(
            {
                "segment_id": hit.segment_id,
                "phrase": phrase,
                "matched_term": hit.source,
                "matched_target": hit.target,
                "reason": "compound_phrase_contains_only_soft_generic_term",
                "suggested_action": "review_glossary_for_compound_term",
                "glossary_rows": list(hit.glossary_rows),
            }
        )
    return gaps


def _compound_phrase(text: str, start: int, end: int) -> str:
    prefix_start = max(0, start - COMPOUND_PREFIX_CHARS)
    prefix = text[prefix_start:start]
    phrase = f"{prefix}{text[start:end]}"
    phrase = "".join(ch for ch in phrase if _is_cjk(ch))
    if len(phrase) > len(text[start:end]) and len(phrase) <= 6:
        return phrase
    return ""


def _is_cjk(ch: str) -> bool:
    return "\u4e00" <= ch <= "\u9fff"
