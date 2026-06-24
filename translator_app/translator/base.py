import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Iterable, List

from translator_app.config import ProviderConfig
from translator_app.models import Segment, TermHit, TranslationResult
from translator_app.json_repair import JsonRepairError, parse_translation_json
from translator_app.prompt import PROMPT_VERSION
from translator_app.translation_cache import TranslationCache, translation_cache_key
from translator_app.translator.protocols import build_request


class BaseTranslator:
    provider_name = "base"

    def translate_segments(
        self, segments: Iterable[Segment], direction: str, term_hits: Iterable[TermHit]
    ) -> List[TranslationResult]:
        raise NotImplementedError


class MockTranslator(BaseTranslator):
    provider_name = "mock"

    def translate_segments(
        self, segments: Iterable[Segment], direction: str, term_hits: Iterable[TermHit]
    ) -> List[TranslationResult]:
        self.prompt_terms = []
        for index, hit in enumerate(term_hits, start=1):
            self.prompt_terms.append(
                {
                    "request_id": f"translate-mock-{index:05d}",
                    "segment_id": hit.segment_id,
                    "source_term": hit.source,
                    "expected_target": hit.target,
                    "glossary_rows": list(hit.glossary_rows),
                    "policy_level": getattr(hit, "policy_level", "hard"),
                }
            )
        return [
            TranslationResult(
                segment_id=segment.id,
                text=f"[mock {direction}] {segment.text}",
                provider=self.provider_name,
                model="mock",
            )
            for segment in segments
        ]

    def correct_terms(
        self, translations: Iterable[TranslationResult], missing_terms: Iterable[TermHit], direction: str
    ) -> List[TranslationResult]:
        by_segment = {item.segment_id: item for item in translations}
        for hit in missing_terms:
            result = by_segment.get(hit.segment_id)
            if result is None:
                continue
            if hit.target not in result.text:
                result = TranslationResult(
                    segment_id=result.segment_id,
                    text=f"{result.text} {hit.target}".strip(),
                    provider=result.provider,
                    model=result.model,
                    raw_status=result.raw_status,
                    error=result.error,
                )
            by_segment[hit.segment_id] = result
        return [by_segment[item.segment_id] for item in translations]


class HttpTranslator(BaseTranslator):
    def __init__(
        self,
        provider_config: ProviderConfig,
        http_client=None,
        timeout: int = 120,
        batch_size: int = 8,
        cache_dir=None,
        max_retries: int = 1,
        retry_backoff: float = 0.5,
        max_concurrency: int = 1,
    ):
        self.provider_config = provider_config
        self.provider_name = provider_config.name
        self.http_client = http_client or RequestsHttpClient()
        self.timeout = timeout
        self.batch_size = max(1, int(batch_size))
        self.cache = TranslationCache(cache_dir) if cache_dir is not None else None
        self.max_retries = max(1, int(max_retries))
        self.retry_backoff = retry_backoff
        self.max_concurrency = max(1, int(max_concurrency))
        self.prompt_terms = []

    def translate_segments(
        self, segments: Iterable[Segment], direction: str, term_hits: Iterable[TermHit]
    ) -> List[TranslationResult]:
        segment_list = list(segments)
        hits = list(term_hits)
        self.prompt_terms = []
        results_by_id = {}
        for segment in segment_list:
            cached = self._read_cache(segment, direction, hits)
            if cached is None:
                continue
            else:
                results_by_id[segment.id] = cached
        batches = _batched(segment_list, self.batch_size)
        pending_batches = []
        for batch_index, batch in enumerate(batches):
            pending_batch = [segment for segment in batch if segment.id not in results_by_id]
            if not pending_batch:
                continue
            segment_ids = {segment.id for segment in pending_batch}
            batch_hits = [hit for hit in hits if hit.segment_id in segment_ids]
            context_segments = self._collect_batch_context(batch_index, batches)
            pending_batches.append((pending_batch, batch_hits, context_segments))
        for pending_batch, batch_hits, context_segments, batch_results in self._translate_pending_batches(
            pending_batches, direction
        ):
            for result in batch_results:
                results_by_id[result.segment_id] = result
                self._write_cache(result, pending_batch, direction, hits)
        return [results_by_id[segment.id] for segment in segment_list]

    def _translate_pending_batches(self, pending_batches, direction: str):
        if self.max_concurrency == 1 or len(pending_batches) <= 1:
            for pending_batch, batch_hits, context_segments in pending_batches:
                yield pending_batch, batch_hits, context_segments, self._translate_segment_batch(
                    pending_batch, direction, batch_hits, context_segments
                )
            return
        with ThreadPoolExecutor(max_workers=self.max_concurrency) as executor:
            futures = {
                executor.submit(self._translate_segment_batch, pending_batch, direction, batch_hits, context_segments): (
                    pending_batch,
                    batch_hits,
                    context_segments,
                )
                for pending_batch, batch_hits, context_segments in pending_batches
            }
            for future in as_completed(futures):
                pending_batch, batch_hits, context_segments = futures[future]
                yield pending_batch, batch_hits, context_segments, future.result()

    def _translate_segment_batch(
        self, segment_list: List[Segment], direction: str, term_hits: List[TermHit], context_segments: List[Segment] = None
    ) -> List[TranslationResult]:
        request = build_request(
            self.provider_config,
            segment_list,
            direction,
            term_hits,
            mode="translate",
            context_segments=context_segments or [],
        )
        self._record_prompt_terms(segment_list, term_hits)
        try:
            response = self._post_with_retries(request)
            content = _extract_openai_message_content(response)
        except Exception as exc:
            return self._handle_batch_failure(segment_list, direction, term_hits, exc)
        try:
            rows = parse_translation_json(content)
            translations_by_id = {row.get("id"): row.get("translation", "") for row in rows}
        except JsonRepairError:
            if len(segment_list) != 1:
                results: List[TranslationResult] = []
                for segment in segment_list:
                    segment_hits = [hit for hit in term_hits if hit.segment_id == segment.id]
                    results.extend(self._translate_segment_batch([segment], direction, segment_hits))
                return results
            translations_by_id = {segment_list[0].id: content.strip()}
        return [
            TranslationResult(
                segment_id=segment.id,
                text=translations_by_id.get(segment.id, ""),
                provider=self.provider_name,
                model=self.provider_config.model,
            )
            for segment in segment_list
        ]

    def _record_prompt_terms(self, segment_list: List[Segment], term_hits: List[TermHit]) -> None:
        segment_ids = {segment.id for segment in segment_list}
        request_id = f"translate-{len({item['request_id'] for item in self.prompt_terms}) + 1:05d}"
        for hit in term_hits:
            if hit.segment_id not in segment_ids:
                continue
            self.prompt_terms.append(
                {
                    "request_id": request_id,
                    "segment_id": hit.segment_id,
                    "source_term": hit.source,
                    "expected_target": hit.target,
                    "glossary_rows": list(hit.glossary_rows),
                    "policy_level": getattr(hit, "policy_level", "hard"),
                }
            )

    def _collect_batch_context(self, batch_index: int, batches: List[List[Segment]]) -> List[Segment]:
        context: List[Segment] = []
        if batch_index > 0 and batches[batch_index - 1]:
            context.append(batches[batch_index - 1][-1])
        if batch_index + 1 < len(batches) and batches[batch_index + 1]:
            context.append(batches[batch_index + 1][0])
        return context

    def correct_terms(
        self, translations: Iterable[TranslationResult], missing_terms: Iterable[TermHit], direction: str
    ) -> List[TranslationResult]:
        translation_list = list(translations)
        by_segment = {item.segment_id: item for item in translation_list}
        missing_list = list(missing_terms)
        if not missing_list:
            return translation_list
        segments = [
            Segment(id=item.segment_id, block_id=item.segment_id, text=by_segment[item.segment_id].text)
            for item in missing_list
            if item.segment_id in by_segment
        ]
        if not segments:
            return translation_list
        request = build_request(self.provider_config, segments, direction, missing_list, mode="correction")
        response = self._post_with_retries(request)
        content = _extract_openai_message_content(response)
        rows = parse_translation_json(content)
        corrected_by_id = {row.get("id"): row.get("translation", "") for row in rows}
        for segment in segments:
            if segment.id in corrected_by_id:
                current = by_segment[segment.id]
                by_segment[segment.id] = TranslationResult(
                    segment_id=current.segment_id,
                    text=corrected_by_id[segment.id],
                    provider=current.provider,
                    model=current.model,
                    raw_status=current.raw_status,
                    error=current.error,
                )
        return [by_segment[item.segment_id] for item in translation_list]

    def _handle_batch_failure(
        self, segment_list: List[Segment], direction: str, term_hits: List[TermHit], exc: Exception
    ) -> List[TranslationResult]:
        if len(segment_list) == 1:
            return [self._failed_result(segment_list[0], exc)]
        results: List[TranslationResult] = []
        for segment in segment_list:
            segment_hits = [hit for hit in term_hits if hit.segment_id == segment.id]
            results.extend(self._translate_segment_batch([segment], direction, segment_hits))
        return results

    def _post_with_retries(self, request):
        last_error = None
        for attempt in range(self.max_retries):
            try:
                return self.http_client.post(
                    request.url,
                    headers=request.headers,
                    json=request.json,
                    timeout=self.timeout,
                )
            except Exception as exc:
                last_error = exc
                if attempt + 1 >= self.max_retries:
                    raise
                if self.retry_backoff:
                    time.sleep(self.retry_backoff * (2**attempt))
        raise last_error

    def _failed_result(self, segment: Segment, exc: Exception) -> TranslationResult:
        return TranslationResult(
            segment_id=segment.id,
            text="",
            provider=self.provider_name,
            model=self.provider_config.model,
            raw_status="failed",
            error=str(exc),
        )

    def _read_cache(self, segment: Segment, direction: str, term_hits: List[TermHit]):
        if self.cache is None:
            return None
        key = translation_cache_key(
            segment,
            direction,
            term_hits,
            PROMPT_VERSION,
            self.provider_config.model,
        )
        return self.cache.read(key, segment.id)

    def _write_cache(
        self,
        result: TranslationResult,
        translated_segments: List[Segment],
        direction: str,
        term_hits: List[TermHit],
    ) -> None:
        if self.cache is None:
            return
        segment_by_id = {segment.id: segment for segment in translated_segments}
        segment = segment_by_id.get(result.segment_id)
        if segment is None:
            return
        key = translation_cache_key(
            segment,
            direction,
            term_hits,
            PROMPT_VERSION,
            self.provider_config.model,
        )
        self.cache.write(key, result)


class RequestsHttpClient:
    def post(self, url, headers, json, timeout):
        import requests

        response = requests.post(url, headers=headers, json=json, timeout=timeout)
        response.raise_for_status()
        return response.json()


def _extract_openai_message_content(response) -> str:
    if "error" in response:
        error = response["error"]
        if isinstance(error, dict):
            raise ValueError(error.get("message") or str(error))
        raise ValueError(str(error))
    return response["choices"][0]["message"]["content"]


def _batched(items: List[Segment], batch_size: int) -> List[List[Segment]]:
    batches: List[List[Segment]] = []
    current: List[Segment] = []
    for segment in items:
        if current and _should_start_new_batch(current, segment, batch_size):
            batches.append(current)
            current = []
        current.append(segment)
        if len(current) >= batch_size:
            batches.append(current)
            current = []
    if current:
        batches.append(current)
    return batches


def _should_start_new_batch(current: List[Segment], next_segment: Segment, batch_size: int) -> bool:
    if len(current) >= batch_size:
        return True
    if len(current) == 1 and _ends_semantic_unit(current[0].text) and not _ends_semantic_unit(next_segment.text):
        return True
    if current and _looks_like_heading(next_segment.text):
        return True
    return False


def _ends_semantic_unit(text: str) -> bool:
    stripped = text.strip()
    return stripped.endswith((".", "。", "?", "？", "!", "！", ":", "：", ";", "；"))


def _looks_like_heading(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return True
    if _ends_semantic_unit(stripped):
        return True
    if len(stripped) <= 40 and stripped[:1].isdigit() and "." in stripped[:8]:
        return True
    return False
