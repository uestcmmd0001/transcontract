from dataclasses import dataclass


@dataclass
class LanguageDetection:
    direction: str
    cjk_ratio: float
    latin_ratio: float
    other_ratio: float

    def to_dict(self):
        return {
            "direction": self.direction,
            "cjk_ratio": self.cjk_ratio,
            "latin_ratio": self.latin_ratio,
            "other_ratio": self.other_ratio,
        }


def _is_cjk(ch: str) -> bool:
    return "\u4e00" <= ch <= "\u9fff"


def _is_latin(ch: str) -> bool:
    return ("a" <= ch.lower() <= "z")


def is_translatable_text(text: str) -> bool:
    result = detect_direction(text)
    dominant_ratio = max(result.cjk_ratio, result.latin_ratio)
    return dominant_ratio > 0.3


def detect_direction(text: str) -> LanguageDetection:
    meaningful = [ch for ch in text if not ch.isspace()]
    if not meaningful:
        return LanguageDetection("en_to_zh", 0.0, 0.0, 1.0)

    cjk = sum(1 for ch in meaningful if _is_cjk(ch))
    latin = sum(1 for ch in meaningful if _is_latin(ch))
    total = len(meaningful)
    cjk_ratio = cjk / total
    latin_ratio = latin / total
    other_ratio = max(0.0, 1.0 - cjk_ratio - latin_ratio)
    direction = "zh_to_en" if cjk >= latin else "en_to_zh"
    return LanguageDetection(direction, cjk_ratio, latin_ratio, other_ratio)
