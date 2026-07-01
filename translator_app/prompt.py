PROMPT_VERSION = "contract-translation-v1"
POSTERIOR_FREE_PROMPT_VERSION = "posterior-free-v1"
POSTERIOR_REWRITE_PROMPT_VERSION = "posterior-rewrite-v1"


def _system_prompt_for_mode(mode: str, direction: str = "zh_to_en") -> str:
    if direction == "en_to_zh":
        lang_line = "Translate every segment FROM English INTO Chinese. The output translation MUST be written in Chinese, never English."
    else:
        lang_line = "Translate every segment FROM Chinese INTO English. The output translation MUST be written in English, never Chinese. Do not merely rephrase the Chinese."

    if mode == "translate_free":
        return "\n".join([
            "You are a professional contract translator.",
            lang_line,
            "Translate with full context awareness. Do NOT apply any external terminology constraints.",
            "Preserve numbers, clause numbers, dates, amounts, currencies, units, product names, and legal references.",
            "Use formal written contract language.",
            "Any context entries are read-only references for understanding continuity; do not translate them and do not include them in output.",
            "Do not add explanations, markdown, comments, or extra fields.",
            'Return only JSON array, one object per segment: {"id": "...", "translation": "...", "term_map": {"source_term_en": "rendered_as_zh", ...}}.',
            "term_map should cover technical terms, equipment names, process names, and domain vocabulary you translated.",
            "term_map is best-effort — omit entries you are not confident about. Use lowercase keys.",
        ])

    if mode == "term_rewrite":
        if direction == "zh_to_en":
            source_desc = "the original Chinese text"
            current_desc = "an existing English translation"
            required_desc = "required English term"
            natural_line = "  3. If a required English term would produce unnatural or broken English, incorporate it as naturally as possible."
        else:
            source_desc = "the original English text"
            current_desc = "an existing Chinese translation"
            required_desc = "required Chinese term"
            natural_line = "  3. If a required Chinese term would produce unnatural or broken Chinese, incorporate it as naturally as possible."
        return "\n".join([
            "You are a professional contract translation editor.",
            "You will receive a list of translation segments. Each segment has:",
            f"  - source: {source_desc}",
            f"  - current_translation: {current_desc}",
            f"  - term_corrections: a list of terminology adjustments to apply; each required_term is the {required_desc}",
            "Your task:",
            "  1. Revise current_translation to use the required_term for each correction.",
            "  2. Minimize all other changes — only adjust text immediately surrounding the changed term for grammatical consistency.",
            natural_line,
            '  4. You may output decision "model_better" if the current rendering is clearly more appropriate for the context — keep current_translation unchanged in that case.',
            '  5. You may output decision "dirty_term_ignored" if the required_term is clearly erroneous or out of context.',
            'Return only JSON array: [{"id": "...", "translation": "...", "actions": [{"source_term": "...", "decision": "revised|already_ok|model_better|dirty_term_ignored", "before": "...", "after": "...", "reason": "..."}]}].',
            "Do not add explanations, markdown, or comments outside the JSON.",
        ])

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
