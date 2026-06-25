import json
import re
from typing import Any, List


class JsonRepairError(ValueError):
    pass


def parse_translation_json(content: str) -> List[dict]:
    candidate = _strip_code_fence(content.strip())
    candidate = re.sub(r",\s*([\]}])", r"\1", candidate)
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError as exc:
        candidate = _extract_json_region(candidate)
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError as second_exc:
            raise JsonRepairError(str(second_exc)) from second_exc

    if isinstance(parsed, dict) and isinstance(parsed.get("segments"), list):
        parsed = parsed["segments"]
    elif isinstance(parsed, dict):
        parsed = [parsed]
    if not isinstance(parsed, list) or not all(isinstance(item, dict) for item in parsed):
        raise JsonRepairError("translation JSON must be a list of objects")
    return [_normalize_row(item) for item in parsed]


def _strip_code_fence(text: str) -> str:
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    return match.group(1).strip() if match else text


def _extract_json_region(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        return stripped
    if stripped.startswith("[") and stripped.endswith("]"):
        return stripped
    start = text.find("[")
    end = text.rfind("]")
    if start >= 0 and end > start:
        return text[start : end + 1]
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        return text[start : end + 1]
    return text


def _normalize_row(item: dict) -> dict:
    translation = item.get("translation")
    if translation is None:
        translation = item.get("text", "")
    return {"id": item.get("id"), "translation": translation}
