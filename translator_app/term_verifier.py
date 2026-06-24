import re
from dataclasses import dataclass
from typing import Dict, Iterable, List

from .glossary import normalize_english
from .models import TermHit, TranslationResult


@dataclass
class TermVerificationReport:
    total_hits: int
    missing: List[TermHit]
    correction_count: int = 0
    correction_failed_count: int = 0
    corrected_term_count: int = 0
    correction_still_missing_count: int = 0
    missing_before_correction: List[TermHit] = None

    @property
    def missing_count(self) -> int:
        return len(self.missing)

    def to_dict(self):
        return {
            "total_hits": self.total_hits,
            "missing_count": self.missing_count,
            "correction_count": self.correction_count,
            "correction_failed_count": self.correction_failed_count,
            "corrected_term_count": self.corrected_term_count,
            "correction_still_missing_count": self.correction_still_missing_count,
            "missing": [hit.to_dict() for hit in self.missing],
            "missing_before_correction": [
                hit.to_dict() for hit in (self.missing_before_correction or [])
            ],
        }


def verify_translation_terms(
    translations: Iterable[TranslationResult], term_hits: Iterable[TermHit]
) -> TermVerificationReport:
    by_segment: Dict[str, TranslationResult] = {item.segment_id: item for item in translations}
    hits = list(term_hits)
    missing: List[TermHit] = []
    for hit in hits:
        result = by_segment.get(hit.segment_id)
        if result is None or not _contains_target(result.text, hit.target):
            missing.append(hit)
    return TermVerificationReport(total_hits=len(hits), missing=missing)


def correct_missing_terms(
    translations: Iterable[TranslationResult],
    term_hits: Iterable[TermHit],
    direction: str,
    translator,
):
    current = list(translations)
    hits = list(term_hits)
    report = verify_translation_terms(current, hits)
    if report.missing_count == 0 or not hasattr(translator, "correct_terms"):
        report.correction_count = 0
        return current, report

    try:
        corrections = translator.correct_terms(current, report.missing, direction)
    except Exception:
        report.correction_failed_count = 1
        return current, report

    by_segment = {item.segment_id: item for item in current}
    correction_count = 0
    for correction in corrections:
        if correction.segment_id in by_segment:
            by_segment[correction.segment_id] = correction
            correction_count += 1
    corrected = [by_segment[item.segment_id] for item in current]
    corrected_report = verify_translation_terms(corrected, hits)
    corrected_report.correction_count = correction_count
    corrected_report.missing_before_correction = report.missing
    before_keys = {_hit_key(hit) for hit in report.missing}
    after_keys = {_hit_key(hit) for hit in corrected_report.missing}
    corrected_report.corrected_term_count = len(before_keys - after_keys)
    corrected_report.correction_still_missing_count = len(before_keys & after_keys)
    return corrected, corrected_report


def _contains_target(text: str, target: str) -> bool:
    if _has_cjk(target):
        return target in text
    normalized_text = normalize_english(text)
    return any(_contains_english_candidate(normalized_text, candidate) for candidate in _target_candidates(target))


def _contains_english_candidate(normalized_text: str, candidate: str) -> bool:
    normalized_target = normalize_english(candidate)
    if not normalized_target:
        return False
    if " " in normalized_target:
        compact_text = normalized_text.replace(" ", "")
        compact_target = normalized_target.replace(" ", "")
        if compact_target and compact_target in compact_text:
            return True
    suffix_pattern = r"(?:s|es|d|ed|ing)?" if _can_match_inflection(normalized_target) else ""
    pattern = r"(?<![a-z0-9])" + re.escape(normalized_target) + suffix_pattern + r"(?![a-z0-9])"
    return re.search(pattern, normalized_text) is not None


def _can_match_inflection(normalized_target: str) -> bool:
    return " " not in normalized_target and len(normalized_target) >= 6


def _target_candidates(target: str) -> List[str]:
    normalized = normalize_english(target)
    candidates = [normalized]
    candidates.extend(_CONTRACT_SYNONYMS.get(normalized, []))
    candidates.extend(_split_known_compound(normalized))
    seen = []
    for candidate in candidates:
        if candidate and candidate not in seen:
            seen.append(candidate)
    return seen


def _split_known_compound(text: str) -> List[str]:
    compact = text.replace(" ", "")
    for left in _KNOWN_COMPOUND_WORDS:
        if compact.startswith(left):
            right = compact[len(left) :]
            if right in _KNOWN_COMPOUND_WORDS:
                return [f"{left} {right}"]
    return []


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def _hit_key(hit: TermHit):
    return (hit.segment_id, hit.source, hit.target, tuple(hit.glossary_rows))


_CONTRACT_SYNONYMS = {
    "attachment": ["annex", "appendix"],
    "attachments": ["annexes", "appendices"],
    "annex": ["attachment", "appendix"],
    "annexes": ["attachments", "appendices"],
}


_KNOWN_COMPOUND_WORDS = {
    "acceptance",
    "commissioning",
    "equipment",
    "material",
    "operation",
    "raw",
}
