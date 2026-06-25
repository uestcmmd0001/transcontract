PROMPT_VERSION = "contract-translation-v1"


def _system_prompt_for_mode(mode: str, direction: str = "zh_to_en") -> str:
    if direction == "en_to_zh":
        lang_line = "Translate every segment FROM English INTO Chinese. The output translation MUST be written in Chinese, never English."
    else:
        lang_line = "Translate every segment FROM Chinese INTO English. The output translation MUST be written in English, never Chinese. Do not merely rephrase the Chinese."
    base = [
        "You are a professional contract translator.",
        lang_line,
        'Return only JSON, with one object per input segment: {"id": "...", "translation": "..."}.',
        "Follow the provided terminology exactly when a term applies.",
        "Preserve numbers, clause numbers, dates, amounts, currencies, units, product names, and legal references.",
        "Use formal written contract language.",
        "Any context entries are read-only references for understanding continuity; do not translate them and do not include them in output.",
        "Do not add explanations, markdown, comments, or extra fields.",
    ]
    if mode == "correction":
        base.insert(2, "This is correction mode: keep the original meaning and improve the translation so missing required terminology is explicitly included.")
        base.insert(3, "Only adjust the affected segment text; do not rewrite unrelated content.")
        base.insert(4, "If a required term is missing, incorporate the specified target term naturally in the translation.")
    return "\n".join(base)


SYSTEM_PROMPT = _system_prompt_for_mode("translate")


def get_system_prompt(mode: str = "translate", direction: str = "zh_to_en") -> str:
    return _system_prompt_for_mode(mode, direction)
