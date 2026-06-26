from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Union


@dataclass
class Block:
    id: str
    type: str
    text: str
    style: str = ""
    position_path: str = ""
    children: List["Block"] = field(default_factory=list)
    rows: int = 0
    cols: int = 0

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["children"] = [child.to_dict() for child in self.children]
        return data


@dataclass
class Segment:
    id: str
    block_id: str
    text: str
    position_path: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Term:
    en: str
    zh: str
    category: str = ""
    normalized_en: str = ""
    normalized_zh: str = ""
    row_indices: List[int] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TermHit:
    segment_id: str
    source: str
    target: str
    start: int
    end: int
    direction: str
    position_path: str = ""
    glossary_rows: List[int] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class FilteredTermHit(TermHit):
    filter_reason: str = ""


@dataclass
class TranslationResult:
    segment_id: str
    text: str
    provider: str
    model: str
    raw_status: str = "ok"
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class IntermediateTranslation(TranslationResult):
    """Pass 1 的翻译结果，含 LLM 自报的术语映射（best-effort，可为空）。"""
    term_map: Dict[str, str] = field(default_factory=dict)
    # key: 英文原词（小写）, value: LLM 在译文中实际使用的中文表达

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        d["term_map"] = self.term_map
        return d


@dataclass
class TermCorrection:
    """单个术语的对齐与修订需求，由 align 阶段产生。"""
    segment_id: str
    source_term: str               # 英文原词（来自词表）
    glossary_target: str           # 词表要求的中文译法
    intermediate_rendering: Optional[str]  # 中间译文实际用的译法（None 表示无法推断）
    policy_level: str              # hard / soft
    needs_rewrite: bool            # 是否需要 Pass 2
    glossary_rows: List[int] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AlignmentResult:
    """一个 segment 的完整词表对齐结果。"""
    segment_id: str
    corrections: List[TermCorrection] = field(default_factory=list)

    @property
    def has_rewrite_needed(self) -> bool:
        return any(c.needs_rewrite for c in self.corrections)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "segment_id": self.segment_id,
            "corrections": [c.to_dict() for c in self.corrections],
        }
