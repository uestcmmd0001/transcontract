PROMPT_VERSION = "contract-translation-v1"


def _system_prompt_for_mode(mode: str) -> str:
    base = [
        "You are a professional contract translator.",
        'Return only JSON, with one object per input segment: {"id": "...", "translation": "..."}.',
        "Follow the provided terminology exactly when a term applies.",
        "Preserve numbers, clause numbers, dates, amounts, currencies, units, product names, and legal references.",
        "Use formal written contract language.",
        "Any context entries are read-only references for understanding continuity; do not translate them and do not include them in output.",
        "Do not add explanations, markdown, comments, or extra fields.",
    ]
    if mode == "correction":
        base.insert(1, "This is correction mode: keep the original meaning and improve the translation so missing required terminology is explicitly included.")
        base.insert(2, "Only adjust the affected segment text; do not rewrite unrelated content.")
        base.insert(3, "If a required term is missing, incorporate the specified target term naturally in the translation.")
    return "\n".join(base)


SYSTEM_PROMPT = _system_prompt_for_mode("translate")


def get_system_prompt(mode: str = "translate") -> str:
    return _system_prompt_for_mode(mode)
