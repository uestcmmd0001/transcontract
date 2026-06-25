import json
from dataclasses import dataclass
from typing import Dict, Iterable, List

from translator_app.config import ProviderConfig
from translator_app.models import Segment, TermHit
from translator_app.prompt import PROMPT_VERSION, get_system_prompt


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
    term_rows = [
        {
            "segment_id": hit.segment_id,
            "source": hit.source,
            "target": hit.target,
        }
        for hit in term_hits
    ]
    user_content = {
        "direction": direction,
        "mode": mode,
        "prompt_version": PROMPT_VERSION,
        "terms": term_rows,
        "segments": segment_rows,
    }
    if context_rows:
        user_content["context"] = context_rows
    return PreparedRequest(
        url=provider.base_url,
        headers={
            "Authorization": f"Bearer {provider.api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": provider.model,
            "messages": [
                {
                    "role": "system",
                    "content": get_system_prompt(mode),
                },
                {"role": "user", "content": json.dumps(user_content, ensure_ascii=False)},
            ],
            "temperature": 0,
        },
    )


def _validate_api_key(provider: ProviderConfig) -> None:
    try:
        provider.api_key.encode("ascii")
    except UnicodeEncodeError as exc:
        env_name = f"{provider.name.upper()}_API_KEY"
        raise ValueError(f"{env_name} must contain only ASCII characters") from exc
