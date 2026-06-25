from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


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
