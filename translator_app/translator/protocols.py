import json
from dataclasses import dataclass
from typing import Dict, Iterable, List

from translator_app.config import ProviderConfig
from translator_app.models import Segment, TermHit
from translator_app.prompt import PROMPT_VERSION, POSTERIOR_FREE_PROMPT_VERSION, POSTERIOR_REWRITE_PROMPT_VERSION, get_system_prompt


@dataclass
class PreparedRequest:
    url: str
    headers: Dict[str, str]
    json: Dict


def build_request(
    provider: ProviderConfig,
    segments: Iterable[Segment],
    direction: str,
    term_hits: Iterable[TermHit],
    mode: str = "translate",
    context_segments: Iterable[Segment] = (),
) -> PreparedRequest:
    if provider.protocol == "auto":
        raise ValueError("protocol auto is not resolved; specify openai_compatible or anthropic_native")
    if mode == "translate_free":
        return build_translate_free_request(provider, segments, direction)
    if mode == "term_rewrite":
        raise ValueError("term_rewrite mode requires build_term_rewrite_request() — call it directly")
    if provider.protocol == "openai_compatible":
        return build_openai_compatible_request(
            provider,
            segments,
            direction,
            term_hits,
            mode=mode,
            context_segments=context_segments,
        )
    if provider.protocol == "anthropic_native":
        raise NotImplementedError("anthropic_native protocol is not implemented yet")
    raise ValueError(f"unsupported protocol: {provider.protocol}")


def _build_glossary_instruction(term_hits, direction: str) -> str:
    """英文主导的术语指令：'use the given English term: cooling water (冷却水); ...'。
    去重，英文译法在前、中文源词括注，整体英文祈使，避免中文淹没 prompt。"""
    seen = set()
    pairs = []
    for hit in term_hits:
        src = (getattr(hit, "source", "") or "").strip()
        tgt = (getattr(hit, "target", "") or "").strip()
        if not src or not tgt:
            continue
        key = (src, tgt)
        if key in seen:
            continue
        seen.add(key)
        if direction == "en_to_zh":
            # 译成中文：中文译法在前、英文源词括注
            pairs.append(f"{tgt} ({src})")
        else:
            # 译成英文：英文译法在前、中文源词括注
            pairs.append(f"{tgt} ({src})")
    if not pairs:
        return ""
    lead = (
        "Apply this glossary — use the given target term for each listed word: "
        if direction != "en_to_zh"
        else "按此词表翻译，每个词使用给定译法："
    )
    return lead + "; ".join(pairs)


def build_openai_compatible_request(
    provider: ProviderConfig,
    segments: Iterable[Segment],
    direction: str,
    term_hits: Iterable[TermHit],
    mode: str = "translate",
    context_segments: Iterable[Segment] = (),
) -> PreparedRequest:
    _validate_api_key(provider)
    segment_rows = [{"id": segment.id, "text": segment.text} for segment in segments]
    context_rows = [{"id": segment.id, "text": segment.text} for segment in context_segments]
    glossary_instruction = _build_glossary_instruction(term_hits, direction)
    user_content = {
        "direction": direction,
        "mode": mode,
        "prompt_version": PROMPT_VERSION,
        "segments": segment_rows,
    }
    if glossary_instruction:
        user_content["glossary_instruction"] = glossary_instruction
    if context_rows:
        user_content["context"] = context_rows
    request_json = {
        "model": provider.model,
        "messages": [
            {
                "role": "system",
                "content": get_system_prompt(mode, direction),
            },
            {"role": "user", "content": json.dumps(user_content, ensure_ascii=False)},
        ],
        "temperature": 0,
    }
    # Qwen3 系列默认开启思考模式（先输出 <think> 再给答案），会污染 JSON 译文输出。
    # 仅对 qwen provider 关闭思考，直接产出译文 JSON；不影响 openai/claudecode。
    if provider.name == "qwen":
        request_json["chat_template_kwargs"] = {"enable_thinking": False}
    return PreparedRequest(
        url=provider.base_url,
        headers={
            "Authorization": f"Bearer {provider.api_key}",
            "Content-Type": "application/json",
        },
        json=request_json,
    )


def _validate_api_key(provider: ProviderConfig) -> None:
    try:
        provider.api_key.encode("ascii")
    except UnicodeEncodeError as exc:
        env_name = f"{provider.name.upper()}_API_KEY"
        raise ValueError(f"{env_name} must contain only ASCII characters") from exc


def build_translate_free_request(
    provider: ProviderConfig,
    segments: Iterable[Segment],
    direction: str,
) -> PreparedRequest:
    """Pass 1：无词表约束的自由翻译，要求 LLM 返回 term_map。"""
    _validate_api_key(provider)
    segment_rows = [{"id": segment.id, "text": segment.text} for segment in segments]
    user_content = {
        "direction": direction,
        "mode": "translate_free",
        "prompt_version": POSTERIOR_FREE_PROMPT_VERSION,
        "segments": segment_rows,
    }
    request_json = {
        "model": provider.model,
        "messages": [
            {"role": "system", "content": get_system_prompt("translate_free", direction)},
            {"role": "user", "content": json.dumps(user_content, ensure_ascii=False)},
        ],
        "temperature": 0,
    }
    if provider.name == "qwen":
        request_json["chat_template_kwargs"] = {"enable_thinking": False}
    return PreparedRequest(
        url=provider.base_url,
        headers={
            "Authorization": f"Bearer {provider.api_key}",
            "Content-Type": "application/json",
        },
        json=request_json,
    )


def build_term_rewrite_request(
    provider: ProviderConfig,
    rewrite_payloads: List[dict],
    direction: str,
) -> PreparedRequest:
    """Pass 2：最小化术语修订，每个 payload 含 id/source/current_translation/term_corrections。"""
    _validate_api_key(provider)
    user_content = {
        "direction": direction,
        "mode": "term_rewrite",
        "prompt_version": POSTERIOR_REWRITE_PROMPT_VERSION,
        "segments": rewrite_payloads,
    }
    request_json = {
        "model": provider.model,
        "messages": [
            {"role": "system", "content": get_system_prompt("term_rewrite", direction)},
            {"role": "user", "content": json.dumps(user_content, ensure_ascii=False)},
        ],
        "temperature": 0,
    }
    if provider.name == "qwen":
        request_json["chat_template_kwargs"] = {"enable_thinking": False}
    return PreparedRequest(
        url=provider.base_url,
        headers={
            "Authorization": f"Bearer {provider.api_key}",
            "Content-Type": "application/json",
        },
        json=request_json,
    )
