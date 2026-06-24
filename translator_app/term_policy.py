import re
from dataclasses import dataclass
from typing import Iterable, List

from .models import FilteredTermHit, TermHit


@dataclass
class TermQuality:
    label: str
    reason: str = ""


@dataclass
class SoftTermHit(TermHit):
    policy_reason: str = ""


@dataclass
class TermPolicyDecision:
    hard_terms: List[TermHit]
    soft_terms: List[SoftTermHit]
    filtered_terms: List[FilteredTermHit]


def assess_term_quality(hit: TermHit) -> TermQuality:
    target = hit.target.strip()
    if not target:
        return TermQuality("low_quality", "target_empty")
    if _is_numeric_or_clause(target):
        return TermQuality("low_quality", "target_numeric_or_clause")
    if _contains_cjk_punctuation(target):
        return TermQuality("low_quality", "target_contains_cjk_punctuation")
    if hit.direction == "zh_to_en" and _contains_cjk(target):
        return TermQuality("low_quality", "target_contains_cjk")
    if _has_embedded_numeric_noise(target):
        return TermQuality("low_quality", "target_contains_embedded_numeric_noise")
    if _has_repeated_abbreviation_noise(target):
        return TermQuality("low_quality", "target_repeated_abbreviation_noise")
    if _contains_glued_function_word(target):
        return TermQuality("low_quality", "target_contains_glued_function_word")
    if _has_glued_known_words(target):
        return TermQuality("low_quality", "target_glued_known_words")
    if _has_suspicious_glued_token(target):
        return TermQuality("low_quality", "target_suspicious_glued_token")
    if _is_multi_candidate(target):
        return TermQuality("soft", "target_multi_candidate")
    if hit.direction == "zh_to_en" and _is_short_generic_pair(hit.source, target):
        return TermQuality("soft", "short_source_generic_target")
    return TermQuality("valid", "")


def apply_term_policy(hits: Iterable[TermHit]) -> TermPolicyDecision:
    hard_terms: List[TermHit] = []
    soft_terms: List[SoftTermHit] = []
    filtered_terms: List[FilteredTermHit] = []
    for hit in hits:
        quality = assess_term_quality(hit)
        if quality.label == "low_quality":
            filtered_terms.append(
                FilteredTermHit(
                    segment_id=hit.segment_id,
                    source=hit.source,
                    target=hit.target,
                    start=hit.start,
                    end=hit.end,
                    direction=hit.direction,
                    position_path=hit.position_path,
                    glossary_rows=list(hit.glossary_rows),
                    filter_reason=quality.reason,
                )
            )
        elif quality.label == "soft":
            soft_terms.append(
                SoftTermHit(
                    segment_id=hit.segment_id,
                    source=hit.source,
                    target=hit.target,
                    start=hit.start,
                    end=hit.end,
                    direction=hit.direction,
                    position_path=hit.position_path,
                    glossary_rows=list(hit.glossary_rows),
                    policy_reason=quality.reason,
                )
            )
        else:
            hard_terms.append(hit)
    return TermPolicyDecision(hard_terms=hard_terms, soft_terms=soft_terms, filtered_terms=filtered_terms)


def _is_numeric_or_clause(text: str) -> bool:
    normalized = text.strip()
    return re.fullmatch(r"\d+(?:[.\-/]\d+)*\.?", normalized) is not None


def _contains_cjk_punctuation(text: str) -> bool:
    return any(ch in text for ch in "，。；：！？（）【】《》、")


def _contains_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def _is_multi_candidate(text: str) -> bool:
    return "," in text or ";" in text or "/" in text


def _is_short_generic_pair(source: str, target: str) -> bool:
    normalized = target.strip().lower()
    generic_targets = {
        "area",
        "country",
        "date",
        "file",
        "info",
        "number",
        "order",
        "plant",
        "project",
        "range",
        "scope",
        "store",
        "supply",
        "term",
        "terms",
        "work",
    }
    return len(source.strip()) <= 2 and normalized in generic_targets


def _contains_glued_function_word(text: str) -> bool:
    tokens = re.findall(r"[a-z]+", text.lower())
    return any(token in {"qualityof"} for token in tokens)


def _has_embedded_numeric_noise(text: str) -> bool:
    return re.search(r"(?i)(?:^|\s)\d+[a-z]+|[a-z]+\d+(?:\s|$)", text) is not None


def _has_repeated_abbreviation_noise(text: str) -> bool:
    tokens = re.findall(r"[A-Za-z]+", text)
    if len(tokens) < 3:
        return False
    return tokens[0].isupper() and tokens[-1] == tokens[0] and len(tokens[0]) >= 2


def _has_glued_known_words(text: str) -> bool:
    for token in re.findall(r"[a-z]{8,}", text.lower()):
        for left in _KNOWN_ENGLISH_WORDS:
            if token.startswith(left):
                right = token[len(left) :]
                if right in _KNOWN_ENGLISH_WORDS:
                    return True
    return False


def _has_suspicious_glued_token(text: str) -> bool:
    suspicious = {
        "aircannon",
        "belttension",
        "characteristicfeature",
        "hydraulicstation",
        "installationengineering",
        "milloperator",
    }
    return any(token.lower() in suspicious for token in re.findall(r"[A-Za-z]+", text))


_KNOWN_ENGLISH_WORDS = {
    "commissioning",
    "material",
    "operation",
    "raw",
}
