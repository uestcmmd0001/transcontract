from dataclasses import dataclass
from typing import Dict, Iterable, List

from .models import FilteredTermHit, TermHit, TranslationResult
from .glossary import normalize_english
from .term_verifier import TermVerificationReport, _contains_target
from .term_policy import assess_term_quality


@dataclass
class AuditData:
    occurrences: List[Dict]
    entries: Dict[int, Dict]


def collect_audit(
    hits: Iterable[TermHit],
    prompt_terms: Iterable[Dict],
    translations: Iterable[TranslationResult],
    report: TermVerificationReport,
    filtered_hits: Iterable[FilteredTermHit] = (),
) -> AuditData:
    hit_list = list(hits)
    prompt_keys = {_prompt_key(item): item for item in prompt_terms}
    missing_before_keys = {_hit_key(hit) for hit in (report.missing_before_correction or [])}
    translations_by_segment = {item.segment_id: item for item in translations}
    occurrences: List[Dict] = []
    entries: Dict[int, Dict] = {}
    for hit in hit_list:
        key = _hit_key(hit)
        prompt_item = prompt_keys.get(key)
        in_prompt = prompt_item is not None
        policy_level = (prompt_item or {}).get("policy_level", "hard" if in_prompt else "")
        result = translations_by_segment.get(hit.segment_id)
        present = result is not None and _contains_target(result.text, hit.target)
        corrected = in_prompt and key in missing_before_keys and present
        override_target = _model_override_target(hit, result.text if result is not None else "")
        status = _status(hit, in_prompt, present, corrected, policy_level, override_target)
        row = {
            "segment_id": hit.segment_id,
            "source_term": hit.source,
            "expected_target": hit.target,
            "override_target": override_target,
            "source_snippet": hit.source,
            "glossary_rows": ",".join(str(item) for item in hit.glossary_rows),
            "in_prompt": in_prompt,
            "matched_before_translation": True,
            "present_after_translation": present,
            "corrected": corrected,
            "policy_level": policy_level,
            "final_status": status,
        }
        occurrences.append(row)
        for glossary_row in hit.glossary_rows:
            entry = entries.setdefault(
                glossary_row,
                {
                    "status": status,
                    "match_count": 0,
                    "segment_ids": [],
                },
            )
            entry["match_count"] += 1
            if hit.segment_id not in entry["segment_ids"]:
                entry["segment_ids"].append(hit.segment_id)
            entry["status"] = _stronger_status(entry["status"], status)
    for hit in filtered_hits:
        status = _filtered_status(hit)
        row = {
            "segment_id": hit.segment_id,
            "source_term": hit.source,
            "expected_target": hit.target,
            "source_snippet": hit.source,
            "glossary_rows": ",".join(str(item) for item in hit.glossary_rows),
            "in_prompt": False,
            "matched_before_translation": True,
            "present_after_translation": False,
            "corrected": False,
            "filter_reason": hit.filter_reason,
            "policy_level": "filtered",
            "final_status": status,
        }
        occurrences.append(row)
        for glossary_row in hit.glossary_rows:
            entry = entries.setdefault(
                glossary_row,
                {
                    "status": status,
                    "match_count": 0,
                    "segment_ids": [],
                },
            )
            entry["match_count"] += 1
            if hit.segment_id not in entry["segment_ids"]:
                entry["segment_ids"].append(hit.segment_id)
            entry["status"] = _stronger_status(entry["status"], status)
    return AuditData(occurrences=occurrences, entries=entries)


def collect_posterior_audit(
    hits: Iterable[TermHit],
    revision_actions: Iterable[Dict],
    translations: Iterable[TranslationResult],
    filtered_hits: Iterable[FilteredTermHit] = (),
) -> AuditData:
    hit_list = list(hits)
    action_by_key = {}
    for action in revision_actions:
        key = (action.get("segment_id"), action.get("source_term"))
        if key[0] and key[1]:
            action_by_key[key] = action
    translations_by_segment = {item.segment_id: item for item in translations}
    occurrences: List[Dict] = []
    entries: Dict[int, Dict] = {}
    for hit in hit_list:
        action = action_by_key.get((hit.segment_id, hit.source), {})
        decision = action.get("decision")
        result = translations_by_segment.get(hit.segment_id)
        present = result is not None and _contains_target(result.text, hit.target)
        status = decision or ("already_ok" if present else "still_missing_after_rewrite")
        row = {
            "segment_id": hit.segment_id,
            "source_term": hit.source,
            "expected_target": hit.target,
            "override_target": "",
            "source_snippet": hit.source,
            "glossary_rows": ",".join(str(item) for item in hit.glossary_rows),
            "in_prompt": False,
            "matched_before_translation": True,
            "present_after_translation": present,
            "corrected": status == "revised",
            "filter_reason": "",
            "policy_level": getattr(hit, "policy_level", "hard"),
            "final_status": status,
            "decision_reason": action.get("reason", ""),
        }
        occurrences.append(row)
        for glossary_row in hit.glossary_rows:
            entry = entries.setdefault(
                glossary_row,
                {"status": status, "match_count": 0, "segment_ids": []},
            )
            entry["match_count"] += 1
            if hit.segment_id not in entry["segment_ids"]:
                entry["segment_ids"].append(hit.segment_id)
            entry["status"] = _stronger_status(entry["status"], status)
    for hit in filtered_hits:
        status = _filtered_status(hit)
        row = {
            "segment_id": hit.segment_id,
            "source_term": hit.source,
            "expected_target": hit.target,
            "source_snippet": hit.source,
            "glossary_rows": ",".join(str(item) for item in hit.glossary_rows),
            "in_prompt": False,
            "matched_before_translation": True,
            "present_after_translation": False,
            "corrected": False,
            "filter_reason": hit.filter_reason,
            "policy_level": "filtered",
            "final_status": status,
        }
        occurrences.append(row)
        for glossary_row in hit.glossary_rows:
            entry = entries.setdefault(
                glossary_row,
                {"status": status, "match_count": 0, "segment_ids": []},
            )
            entry["match_count"] += 1
            if hit.segment_id not in entry["segment_ids"]:
                entry["segment_ids"].append(hit.segment_id)
            entry["status"] = _stronger_status(entry["status"], status)
    return AuditData(occurrences=occurrences, entries=entries)


def _hit_key(hit: TermHit):
    return (hit.segment_id, hit.source, hit.target, tuple(hit.glossary_rows))


def _prompt_key(item: Dict):
    return (
        item.get("segment_id"),
        item.get("source_term"),
        item.get("expected_target"),
        tuple(item.get("glossary_rows") or []),
    )


def _status(
    hit: TermHit,
    in_prompt: bool,
    present: bool,
    corrected: bool,
    policy_level: str,
    override_target: str = "",
) -> str:
    if policy_level == "soft":
        return "soft_used" if present else "soft_not_used"
    if in_prompt and present and assess_term_quality(hit).label == "low_quality":
        return "injected_misused"
    if in_prompt and corrected:
        return "injected_corrected"
    if in_prompt and present:
        return "injected_honored"
    if in_prompt and override_target:
        return "overridden_by_model"
    if in_prompt:
        return "injected_missing"
    return "matched_not_injected"


def _filtered_status(hit: FilteredTermHit) -> str:
    if assess_term_quality(hit).label == "low_quality":
        return "filtered_low_quality"
    return "matched_filtered"


def _stronger_status(current: str, candidate: str) -> str:
    order = {
        "injected_misused": 7,
        "filtered_low_quality": 6,
        "injected_missing": 5,
        "overridden_by_model": 5,
        "injected_corrected": 4,
        "matched_not_injected": 3,
        "matched_filtered": 2,
        "revision_failed": 6,
        "still_missing_after_rewrite": 5,
        "revised": 4,
        "dirty_term_ignored": 4,
        "model_better": 3,
        "already_ok": 1,
        "soft_used": 1,
        "soft_not_used": 1,
        "injected_honored": 1,
    }
    return candidate if order.get(candidate, 0) > order.get(current, 0) else current


def _model_override_target(hit: TermHit, translation_text: str) -> str:
    if not translation_text:
        return ""
    normalized_target = normalize_english(hit.target)
    alternatives = _OVERRIDE_TARGETS.get(normalized_target, [])
    for alternative in alternatives:
        if _contains_target(translation_text, alternative):
            return alternative
    return ""


_OVERRIDE_TARGETS = {
    "offer": ["provide", "provided", "supply", "supplied", "furnish", "furnished"],
    "property": ["performance", "performances"],
    "pass": ["through", "by", "via"],
    "protocol": ["agreement", "contract"],
}
