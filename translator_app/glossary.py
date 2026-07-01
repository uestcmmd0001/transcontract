import hashlib
import json
import re
from pathlib import Path
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple, Union

from openpyxl import load_workbook

from .models import FilteredTermHit, Term, TermHit


GLOSSARY_RULE_VERSION = "v3"


@dataclass
class GlossaryMatchResult:
    accepted: List[TermHit]
    filtered: List[FilteredTermHit]


def normalize_english(text: str) -> str:
    lowered = text.lower().replace("-", " ")
    return re.sub(r"\s+", " ", lowered).strip()


class Glossary:
    def __init__(self, terms: Iterable[Term]):
        self.terms = []
        for term in terms:
            normalized = Term(
                en=term.en.strip(),
                zh=term.zh.strip(),
                category=term.category,
                normalized_en=term.normalized_en or normalize_english(term.en),
                normalized_zh=term.normalized_zh or term.zh.strip(),
                row_indices=list(term.row_indices),
            )
            if normalized.en and normalized.zh:
                self.terms.append(normalized)
        self.matcher_name = "trie"
        self._zh_matcher = _TrieMatcher()
        self._en_matcher = _TrieMatcher()
        for term in self.terms:
            self._zh_matcher.add(term.normalized_zh, term)
            self._en_matcher.add(term.normalized_en, term)

    def match(self, text: str, direction: str, segment_id: str) -> List[TermHit]:
        return self.match_with_audit(text, direction, segment_id).accepted

    def match_with_audit(self, text: str, direction: str, segment_id: str) -> GlossaryMatchResult:
        if direction == "zh_to_en":
            return self._match_chinese(text, segment_id)
        return self._match_english(text, segment_id)

    def _match_chinese(self, text: str, segment_id: str) -> GlossaryMatchResult:
        candidates = []
        filtered = []
        for term, start, end in self._zh_matcher.find(text):
            if len(term.zh) < 2:
                filtered.append(
                    FilteredTermHit(
                        segment_id=segment_id,
                        source=term.zh,
                        target=term.en,
                        start=start,
                        end=end,
                        direction="zh_to_en",
                        glossary_rows=list(term.row_indices),
                        filter_reason="zh_single_character",
                    )
                )
                continue
            candidates.append(
                TermHit(
                    segment_id=segment_id,
                    source=term.zh,
                    target=term.en,
                    start=start,
                    end=end,
                    direction="zh_to_en",
                    glossary_rows=list(term.row_indices),
                )
            )
        return GlossaryMatchResult(accepted=_select_longest_non_overlapping(candidates), filtered=filtered)

    def _match_english(self, text: str, segment_id: str) -> GlossaryMatchResult:
        normalized_text = normalize_english(text)
        candidates = []
        filtered = []
        for term, start, end in self._en_matcher.find(normalized_text):
            if _has_english_word_boundaries(normalized_text, start, end):
                candidates.append(
                    TermHit(
                        segment_id=segment_id,
                        source=term.en,
                        target=term.zh,
                        start=start,
                        end=end,
                        direction="en_to_zh",
                        glossary_rows=list(term.row_indices),
                    )
                )
            else:
                filtered.append(
                    FilteredTermHit(
                        segment_id=segment_id,
                        source=term.en,
                        target=term.zh,
                        start=start,
                        end=end,
                        direction="en_to_zh",
                        glossary_rows=list(term.row_indices),
                        filter_reason="english_word_boundary",
                    )
                )
        return GlossaryMatchResult(accepted=_select_longest_non_overlapping(candidates), filtered=filtered)

    def low_quality_report(self):
        empty_rows = 0
        pair_counts = {}
        english_to_zh = {}
        english_friction = []
        short_terms = []
        for term in self.terms:
            if not term.en or not term.zh:
                empty_rows += 1
                continue
            pair = (term.en.strip(), term.zh.strip())
            pair_counts[pair] = pair_counts.get(pair, 0) + 1
            english_to_zh.setdefault(term.normalized_en, set()).add(term.normalized_zh)
            if len(term.zh) < 2:
                short_terms.append(term.zh)
            if _looks_like_english_friction(term.en):
                english_friction.append(term.en)
        duplicate_pairs = sum(1 for count in pair_counts.values() if count > 1)
        conflicts = sum(1 for values in english_to_zh.values() if len(values) > 1)
        return {
            "empty_rows": empty_rows,
            "duplicate_pairs": duplicate_pairs,
            "conflicts": conflicts,
            "short_terms": sorted(set(short_terms)),
            "english_friction": sorted(set(english_friction)),
        }


class _TrieMatcher:
    def __init__(self):
        self.root: Dict[str, Dict] = {}

    def add(self, pattern: str, term: Term) -> None:
        if not pattern:
            return
        node = self.root
        for char in pattern:
            node = node.setdefault(char, {})
        node.setdefault("_terms", []).append(term)

    def find(self, text: str) -> List[Tuple[Term, int, int]]:
        matches: List[Tuple[Term, int, int]] = []
        for start in range(len(text)):
            node = self.root
            for end in range(start, len(text)):
                node = node.get(text[end])
                if node is None:
                    break
                for term in node.get("_terms", []):
                    matches.append((term, start, end + 1))
        return matches


def _has_english_word_boundaries(text: str, start: int, end: int) -> bool:
    before = text[start - 1] if start > 0 else ""
    after = text[end] if end < len(text) else ""
    return not before.isalnum() and not after.isalnum()


def _looks_like_english_friction(text: str) -> bool:
    normalized = normalize_english(text)
    return len(normalized.split()) >= 4 or any(token.isalpha() and len(token) > 12 for token in normalized.split())


def _select_longest_non_overlapping(hits: List[TermHit]) -> List[TermHit]:
    selected: List[TermHit] = []
    for hit in sorted(hits, key=lambda item: (item.start, -(item.end - item.start))):
        if any(not (hit.end <= other.start or hit.start >= other.end) for other in selected):
            continue
        selected.append(hit)
    return selected


def glossary_cache_key(path: Union[str, Path], rule_version: str = GLOSSARY_RULE_VERSION) -> str:
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    return f"{rule_version}_{digest}"


def load_glossary(
    path: Union[str, Path],
    limit: Optional[int] = None,
    cache_dir: Optional[Union[str, Path]] = None,
) -> Glossary:
    path = Path(path)
    cache_path = _glossary_cache_path(path, cache_dir) if cache_dir is not None and limit is None else None
    if cache_path is not None and cache_path.exists():
        terms = [Term(**item) for item in json.loads(cache_path.read_text(encoding="utf-8"))["terms"]]
        return Glossary(terms)

    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xlsm", ".xltx", ".xltm"}:
        terms = _load_excel_terms(path, limit)
    elif suffix == ".docx":
        terms = _load_word_terms(path, limit)
    else:
        raise ValueError(f"Unsupported glossary file type: {suffix or '<none>'}")
    glossary = Glossary(terms)
    if cache_path is not None:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "cache_key": glossary_cache_key(path),
            "rule_version": GLOSSARY_RULE_VERSION,
            "terms": [term.to_dict() for term in glossary.terms],
        }
        cache_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return glossary


def _load_excel_terms(path: Path, limit: Optional[int]) -> List[Term]:
    workbook = load_workbook(str(path), read_only=True, data_only=True)
    sheet = workbook.active
    terms: List[Term] = []
    for row_index, row in enumerate(sheet.iter_rows(values_only=True), start=1):
        if limit is not None and len(terms) >= limit:
            break
        term = _term_from_row(row, row_index)
        if term is not None:
            terms.append(term)
    return terms


def _load_word_terms(path: Path, limit: Optional[int]) -> List[Term]:
    from docx import Document

    document = Document(str(path))
    terms: List[Term] = []
    row_index = 0
    for table in document.tables:
        for row in table.rows:
            row_index += 1
            if limit is not None and len(terms) >= limit:
                return terms
            term = _term_from_row(_word_row_raw_cell_texts(row), row_index)
            if term is not None:
                terms.append(term)
    return terms


def _word_row_raw_cell_texts(row) -> List[str]:
    values = []
    for cell in row._tr.tc_lst:
        wrapper = row.cells[0].__class__(cell, row._parent)
        values.append(wrapper.text)
    return values


def _term_from_row(row, row_index: int) -> Optional[Term]:
    en = str(row[0]).strip() if row and row[0] is not None else ""
    zh = str(row[1]).strip() if len(row) > 1 and row[1] is not None else ""
    category = str(row[2]).strip() if len(row) > 2 and row[2] is not None else ""
    if row_index == 1 and _looks_like_header(en, zh):
        return None
    if en and zh:
        return Term(en=en, zh=zh, category=category, row_indices=[row_index])
    return None


def _glossary_cache_path(path: Union[str, Path], cache_dir: Union[str, Path]) -> Path:
    return Path(cache_dir) / "glossary" / f"{glossary_cache_key(path)}.json"


def _looks_like_header(en: str, zh: str) -> bool:
    left = en.strip().lower()
    right = zh.strip().lower()
    return left in {"english", "en", "英文"} and right in {"中文", "chinese", "zh"}
