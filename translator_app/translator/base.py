import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, Iterable, List, Tuple

from translator_app.config import ProviderConfig
from translator_app.models import IntermediateTranslation, Segment, TermCorrection, TermHit, TranslationResult
from translator_app.json_repair import JsonRepairError, parse_translation_json
from translator_app.prompt import PROMPT_VERSION, POSTERIOR_FREE_PROMPT_VERSION, POSTERIOR_REWRITE_PROMPT_VERSION
from translator_app.translation_cache import TranslationCache, translation_cache_key, posterior_pass1_cache_key, posterior_pass2_cache_key
from translator_app.translator.protocols import build_request, build_translate_free_request, build_term_rewrite_request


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

    def translate_free_segments(
        self, segments: Iterable[Segment], direction: str
    ) -> List[IntermediateTranslation]:
        results = []
        for segment in segments:
            # Mock: extract first few words as simulated term_map
            words = segment.text.split()
            term_map = {}
            if len(words) >= 2:
                key = " ".join(words[:2]).lower().strip(".,;:")
                term_map[key] = f"[模拟译词:{key}]"
            results.append(
                IntermediateTranslation(
                    segment_id=segment.id,
                    text=f"[mock free {direction}] {segment.text}",
                    provider=self.provider_name,
                    model="mock",
                    term_map=term_map,
                )
            )
        return results

    def rewrite_terms(
        self, rewrite_payloads: List[dict], direction: str
    ) -> List[Tuple[TranslationResult, List[dict]]]:
        results = []
        for payload in rewrite_payloads:
            seg_id = payload["id"]
            current = payload.get("current_translation", "")
            corrections = payload.get("term_corrections", [])
            actions = []
            revised = current
            for correction in corrections:
                required = correction.get("required_term", "")
                current_rendering = correction.get("current_rendering")
                if current_rendering and current_rendering in revised and required:
                    revised = revised.replace(current_rendering, required, 1)
                    actions.append({
                        "source_term": correction.get("source_term", ""),
                        "decision": "revised",
                        "before": current_rendering,
                        "after": required,
                        "reason": "mock revision",
                    })
                else:
                    actions.append({
                        "source_term": correction.get("source_term", ""),
                        "decision": "already_ok",
                        "before": current_rendering or "",
                        "after": current_rendering or "",
                        "reason": "already matches",
                    })
            results.append((
                TranslationResult(
                    segment_id=seg_id,
                    text=revised,
                    provider=self.provider_name,
                    model="mock",
                ),
                actions,
            ))
        return results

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

    def translate_free_segments(
        self, segments: Iterable[Segment], direction: str
    ) -> List[IntermediateTranslation]:
        """Pass 1：无词表约束的自由翻译，返回含 term_map 的 IntermediateTranslation 列表。"""
        segment_list = list(segments)
        pass1_cache = TranslationCache(self.cache.root.parent, namespace="pass1") if self.cache else None
        results_by_id: Dict[str, IntermediateTranslation] = {}

        # 读缓存
        if pass1_cache:
            for segment in segment_list:
                key = posterior_pass1_cache_key(segment, direction, POSTERIOR_FREE_PROMPT_VERSION, self.provider_config.model)
                cached = pass1_cache.read_intermediate(key, segment.id)
                if cached is not None:
                    results_by_id[segment.id] = IntermediateTranslation(
                        segment_id=cached.segment_id,
                        text=cached.text,
                        provider=cached.provider,
                        model=cached.model,
                        raw_status=cached.raw_status,
                        error=cached.error,
                        term_map=dict(cached.term_map),
                    )

        pending = [s for s in segment_list if s.id not in results_by_id]
        cached_count = len(segment_list) - len(pending)

        batches = _batched(pending, self.batch_size)
        for batch in batches:
            batch_results = self._translate_free_batch(batch, direction)
            for result in batch_results:
                results_by_id[result.segment_id] = result
                if pass1_cache and result.raw_status == "ok":
                    seg = next((s for s in batch if s.id == result.segment_id), None)
                    if seg:
                        key = posterior_pass1_cache_key(seg, direction, POSTERIOR_FREE_PROMPT_VERSION, self.provider_config.model)
                        pass1_cache.write(key, result)

        print(f"  [Pass 1] 共翻译 {len(segment_list)} 段，缓存命中 {cached_count} 段，新翻译 {len(pending)} 段")
        return [results_by_id[s.id] for s in segment_list]

    def _translate_free_batch(self, segment_list: List[Segment], direction: str) -> List[IntermediateTranslation]:
        request = build_translate_free_request(self.provider_config, segment_list, direction)
        try:
            response = self._post_with_retries(request)
            content = _extract_openai_message_content(response)
        except Exception as exc:
            return [
                IntermediateTranslation(
                    segment_id=s.id, text="", provider=self.provider_name,
                    model=self.provider_config.model, raw_status="failed", error=str(exc),
                )
                for s in segment_list
            ]
        try:
            rows = _parse_json_preserve_fields(content)
        except JsonRepairError:
            if len(segment_list) != 1:
                results: List[IntermediateTranslation] = []
                for segment in segment_list:
                    results.extend(self._translate_free_batch([segment], direction))
                return results
            rows = [{"id": segment_list[0].id, "translation": content.strip()}]

        by_id: Dict[str, dict] = {row.get("id"): row for row in rows}
        results = []
        for segment in segment_list:
            row = by_id.get(segment.id, {})
            translation_text = row.get("translation", "")
            term_map = row.get("term_map", {})
            if not isinstance(term_map, dict):
                term_map = {}
            result = IntermediateTranslation(
                segment_id=segment.id,
                text=translation_text,
                provider=self.provider_name,
                model=self.provider_config.model,
                term_map={k.lower(): v for k, v in term_map.items()},
            )
            src_preview = segment.text[:40].replace("\n", " ")
            tgt_preview = translation_text[:40].replace("\n", " ")
            map_preview = dict(list(term_map.items())[:3])
            print(f"  [Pass 1] {segment.id}: \"{src_preview}\" → \"{tgt_preview}\" | term_map: {map_preview}")
            results.append(result)
        return results

    def rewrite_terms(
        self, rewrite_payloads: List[dict], direction: str
    ) -> List[Tuple[TranslationResult, List[dict]]]:
        """Pass 2：最小化术语修订，返回 (TranslationResult, actions) 列表。"""
        if not rewrite_payloads:
            return []
        pass2_cache = TranslationCache(self.cache.root.parent, namespace="pass2") if self.cache else None
        results: List[Tuple[TranslationResult, List[dict]]] = []
        pending_payloads = []

        for payload in rewrite_payloads:
            if pass2_cache:
                corrections = [
                    TermCorrection(
                        segment_id=payload["id"],
                        source_term=c.get("source_term", ""),
                        glossary_target=c.get("required_term", ""),
                        intermediate_rendering=c.get("current_rendering"),
                        policy_level=c.get("policy_level", "hard"),
                        needs_rewrite=True,
                    )
                    for c in payload.get("term_corrections", [])
                ]
                key = posterior_pass2_cache_key(
                    payload.get("current_translation", ""),
                    corrections,
                    POSTERIOR_REWRITE_PROMPT_VERSION,
                    self.provider_config.model,
                )
                cached = pass2_cache.read(key, payload["id"])
                if cached is not None:
                    cached_actions = pass2_cache.read_actions(key) or []
                    results.append((cached, cached_actions))
                    continue
            pending_payloads.append(payload)

        batches = [pending_payloads[i:i + self.batch_size] for i in range(0, len(pending_payloads), self.batch_size)]
        pending_results: Dict[str, Tuple[TranslationResult, List[dict], dict]] = {}
        for batch, batch_results in self._rewrite_pending_batches(batches, direction):
            for result, actions, payload in zip(batch_results[0], batch_results[1], batch):
                pending_results[payload["id"]] = (result, actions, payload)
                if pass2_cache and result.raw_status == "ok":
                    corrections = [
                        TermCorrection(
                            segment_id=payload["id"],
                            source_term=c.get("source_term", ""),
                            glossary_target=c.get("required_term", ""),
                            intermediate_rendering=c.get("current_rendering"),
                            policy_level=c.get("policy_level", "hard"),
                            needs_rewrite=True,
                        )
                        for c in payload.get("term_corrections", [])
                    ]
                    key = posterior_pass2_cache_key(
                        payload.get("current_translation", ""),
                        corrections,
                        POSTERIOR_REWRITE_PROMPT_VERSION,
                        self.provider_config.model,
                    )
                    pass2_cache.write(key, result)
                    pass2_cache.write_actions(key, actions)
        for payload in pending_payloads:
            if payload["id"] in pending_results:
                result, actions, _ = pending_results[payload["id"]]
                results.append((result, actions))
        return results

    def _rewrite_pending_batches(self, batches: List[List[dict]], direction: str):
        if self.max_concurrency == 1 or len(batches) <= 1:
            for batch in batches:
                yield batch, self._rewrite_batch(batch, direction)
            return
        with ThreadPoolExecutor(max_workers=self.max_concurrency) as executor:
            futures = {executor.submit(self._rewrite_batch, batch, direction): batch for batch in batches}
            for future in as_completed(futures):
                yield futures[future], future.result()

    def _rewrite_batch(self, payloads: List[dict], direction: str) -> Tuple[List[TranslationResult], List[List[dict]]]:
        request = build_term_rewrite_request(self.provider_config, payloads, direction)
        try:
            response = self._post_with_retries(request)
            content = _extract_openai_message_content(response)
        except Exception as exc:
            failed_results = []
            failed_actions = []
            for payload in payloads:
                failed_results.append(TranslationResult(
                    segment_id=payload["id"],
                    text=payload.get("current_translation", ""),
                    provider=self.provider_name,
                    model=self.provider_config.model,
                    raw_status="failed",
                    error=str(exc),
                ))
                failed_actions.append([{
                    "segment_id": payload["id"],
                    "source_term": "",
                    "decision": "revision_failed",
                    "before": "",
                    "after": "",
                    "reason": str(exc),
                }])
            return failed_results, failed_actions

        try:
            rows = _parse_json_preserve_fields(content)
        except JsonRepairError:
            if len(payloads) != 1:
                all_results = []
                all_actions = []
                for payload in payloads:
                    r, a = self._rewrite_batch([payload], direction)
                    all_results.extend(r)
                    all_actions.extend(a)
                return all_results, all_actions
            rows = [{"id": payloads[0]["id"], "translation": content.strip(), "actions": []}]

        by_id = {row.get("id"): row for row in rows}
        result_list = []
        action_list = []
        for payload in payloads:
            row = by_id.get(payload["id"], {})
            translation_text = row.get("translation", payload.get("current_translation", ""))
            actions = row.get("actions", [])
            if not isinstance(actions, list):
                actions = []
            for action in actions:
                action["segment_id"] = payload["id"]
            result_list.append(TranslationResult(
                segment_id=payload["id"],
                text=translation_text,
                provider=self.provider_name,
                model=self.provider_config.model,
            ))
            action_list.append(actions)
            for action in actions:
                decision = action.get("decision", "")
                src_term = action.get("source_term", "")
                before = action.get("before", "")
                after = action.get("after", "")
                reason = action.get("reason", "")
                if decision == "revised":
                    print(f"  [Pass 2] {payload['id']}: revised \"{before}\"→\"{after}\" ({reason})")
                elif decision in ("model_better", "dirty_term_ignored"):
                    print(f"  [Pass 2] {payload['id']}: {decision} \"{src_term}\" ({reason})")
        return result_list, action_list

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


def _parse_json_preserve_fields(content: str) -> List[dict]:
    """与 parse_translation_json 类似，但保留 term_map / actions 等额外字段。"""
    import json as _json
    import re as _re

    candidate = content.strip()
    # 去除 markdown code fence
    fence_match = _re.match(r"^```(?:json)?\s*(.*?)\s*```$", candidate, _re.DOTALL)
    if fence_match:
        candidate = fence_match.group(1).strip()
    # 去除尾逗号
    candidate = _re.sub(r",\s*([\]}])", r"\1", candidate)

    def _try_parse(text: str):
        parsed = _json.loads(text)
        if isinstance(parsed, dict) and isinstance(parsed.get("segments"), list):
            parsed = parsed["segments"]
        elif isinstance(parsed, dict):
            parsed = [parsed]
        if not isinstance(parsed, list) or not all(isinstance(item, dict) for item in parsed):
            raise JsonRepairError("JSON must be a list of objects")
        # normalize: ensure id and translation fields exist, but keep all other fields
        result = []
        for item in parsed:
            translation = item.get("translation")
            if translation is None:
                translation = item.get("text", "")
            row = dict(item)
            row["translation"] = translation
            result.append(row)
        return result

    try:
        return _try_parse(candidate)
    except (_json.JSONDecodeError, JsonRepairError):
        pass

    # Extract JSON region
    stripped = candidate.strip()
    if stripped.startswith("[") and stripped.endswith("]"):
        region = stripped
    elif stripped.startswith("{") and stripped.endswith("}"):
        region = stripped
    else:
        start = candidate.find("[")
        end = candidate.rfind("]")
        if start >= 0 and end > start:
            region = candidate[start:end + 1]
        else:
            start = candidate.find("{")
            end = candidate.rfind("}")
            region = candidate[start:end + 1] if start >= 0 and end > start else candidate

    try:
        return _try_parse(region)
    except (_json.JSONDecodeError, JsonRepairError) as exc:
        raise JsonRepairError(str(exc)) from exc
