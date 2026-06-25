from dataclasses import dataclass


@dataclass(frozen=True)
class ColumnRoles:
    left_language: str
    right_language: str
    source_col: str
    translation_col: str
    english_col: str
    chinese_col: str
    source_language: str
    translation_language: str


def column_roles(direction: str) -> ColumnRoles:
    if direction == "zh_to_en":
        return ColumnRoles(
            left_language="english",
            right_language="chinese",
            source_col="right",
            translation_col="left",
            english_col="left",
            chinese_col="right",
            source_language="chinese",
            translation_language="english",
        )
    if direction == "en_to_zh":
        return ColumnRoles(
            left_language="english",
            right_language="chinese",
            source_col="left",
            translation_col="right",
            english_col="left",
            chinese_col="right",
            source_language="english",
            translation_language="chinese",
        )
    raise ValueError(f"Unknown translation direction: {direction}")
