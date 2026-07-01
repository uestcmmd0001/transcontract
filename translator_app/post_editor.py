"""post_editor.py — 后验术语润色阶段（Pass 2）

负责：
1. 将需要修订的 segment 构造成 Pass 2 payload
2. 调用 translator.rewrite_terms() 执行 LLM 润色
3. 合并中间译文与润色结果，输出最终 TranslationResult 列表
4. 打印决策汇总
"""

from typing import Dict, List, Optional, Tuple

from .models import AlignmentResult, IntermediateTranslation, Segment, TermHit, TranslationResult


def build_rewrite_payload(
    alignment: AlignmentResult,
    intermediate: IntermediateTranslation,
    original_segment: Segment,
) -> dict:
    """构造单个 segment 的 Pass 2 请求 payload。

    term_corrections 只包含 needs_rewrite=True 的条目。
    current_rendering 为 None 时省略该字段（LLM 依据 current_translation 自行定位）。
    """
    term_corrections = []
    for correction in alignment.corrections:
        if not correction.needs_rewrite:
            continue
        entry = {
            "source_term": correction.source_term,
            "required_term": correction.glossary_target,
            "policy_level": correction.policy_level,
        }
        if correction.intermediate_rendering is not None:
            entry["current_rendering"] = correction.intermediate_rendering
        term_corrections.append(entry)

    return {
        "id": original_segment.id,
        "source": original_segment.text,
        "current_translation": intermediate.text,
        "term_corrections": term_corrections,
    }


def run_posterior_pass(
    translator,
    intermediates: List[IntermediateTranslation],
    alignments: List[AlignmentResult],
    original_segments: List[Segment],
    direction: str,
) -> Tuple[List[TranslationResult], List[dict]]:
    """执行后验 Pass 2，返回 (最终译文列表, 所有 action 记录列表)。

    - 只有 has_rewrite_needed=True 的 segment 触发 Pass 2 调用。
    - 其余直接复用中间译文（decision 标记为 already_ok）。
    - Pass 2 失败时回退中间译文，action decision="revision_failed"。
    """
    intermediates_by_id: Dict[str, IntermediateTranslation] = {i.segment_id: i for i in intermediates}
    alignments_by_id: Dict[str, AlignmentResult] = {a.segment_id: a for a in alignments}
    segments_by_id: Dict[str, Segment] = {s.id: s for s in original_segments}

    # 构造 Pass 2 payloads（只针对 needs_rewrite 的 segment）
    rewrite_payloads = []
    for segment in original_segments:
        alignment = alignments_by_id.get(segment.id)
        intermediate = intermediates_by_id.get(segment.id)
        if alignment and intermediate and alignment.has_rewrite_needed:
            payload = build_rewrite_payload(alignment, intermediate, segment)
            rewrite_payloads.append(payload)

    # 调用 Pass 2
    rewrite_results: Dict[str, Tuple[TranslationResult, List[dict]]] = {}
    if rewrite_payloads and hasattr(translator, "rewrite_terms"):
        raw_results = translator.rewrite_terms(rewrite_payloads, direction)
        for result, actions in raw_results:
            rewrite_results[result.segment_id] = (result, actions)

    # 合并：构造最终结果 + 收集所有 action 记录
    final_translations = []
    all_actions = []
    decision_counts: Dict[str, int] = {}

    for segment in original_segments:
        intermediate = intermediates_by_id.get(segment.id)
        if intermediate is None:
            continue
        alignment = alignments_by_id.get(segment.id)

        if segment.id in rewrite_results:
            result, actions = rewrite_results[segment.id]
            final_translations.append(result)
            for action in actions:
                action.setdefault("segment_id", segment.id)
            all_actions.extend(actions)
            for action in actions:
                d = action.get("decision", "unknown")
                decision_counts[d] = decision_counts.get(d, 0) + 1
        else:
            # 直接通过：未触发 Pass 2，或无词表命中
            final_translations.append(TranslationResult(
                segment_id=intermediate.segment_id,
                text=intermediate.text,
                provider=intermediate.provider,
                model=intermediate.model,
                raw_status=intermediate.raw_status,
            ))
            # 为 already_ok 的 corrections 生成 audit actions
            if alignment:
                for correction in alignment.corrections:
                    if not correction.needs_rewrite:
                        action = {
                            "source_term": correction.source_term,
                            "decision": "already_ok",
                            "before": correction.intermediate_rendering or correction.glossary_target,
                            "after": correction.glossary_target,
                            "reason": "LLM naturally used correct term",
                            "segment_id": segment.id,
                        }
                        all_actions.append(action)
                        decision_counts["already_ok"] = decision_counts.get("already_ok", 0) + 1

    # 打印决策汇总
    total = sum(decision_counts.values())
    print("\n  [posterior] === 决策汇总 ===")
    print(f"  {'decision':<20} {'count':>6}  {'%':>6}")
    print(f"  {'-'*36}")
    for decision in ["already_ok", "revised", "model_better", "dirty_term_ignored", "revision_failed", "cached"]:
        count = decision_counts.get(decision, 0)
        if count == 0:
            continue
        pct = f"{count / total * 100:.1f}%" if total > 0 else "-"
        print(f"  {decision:<20} {count:>6}  {pct:>6}")

    return final_translations, all_actions


def merge_final_translations(
    intermediates: List[IntermediateTranslation],
    rewrite_results: Dict[str, TranslationResult],
) -> List[TranslationResult]:
    """简单合并工具：rewrite 结果优先，否则降级中间译文。"""
    results = []
    for intermediate in intermediates:
        if intermediate.segment_id in rewrite_results:
            results.append(rewrite_results[intermediate.segment_id])
        else:
            results.append(TranslationResult(
                segment_id=intermediate.segment_id,
                text=intermediate.text,
                provider=intermediate.provider,
                model=intermediate.model,
                raw_status=intermediate.raw_status,
            ))
    return results


def build_pass2_term_hits(
    all_actions: List[dict],
    original_segments: List[Segment],
    glossary_hits: List[TermHit] = None,
) -> List[TermHit]:
    """将 Pass 2 的 revised 决策转为 TermHit 列表，供 docx_writer 高亮使用。

    英文侧：用 source_term 在原文里定位（start/end）。
    中文侧：用 after（修订后的中文术语）在译文里查找，由 docx_writer 的
    _highlight_targets_in_paragraph 负责。
    """
    segments_by_id = {s.id: s for s in original_segments}
    rows_by_term = {
        (hit.segment_id, hit.source): list(hit.glossary_rows)
        for hit in (glossary_hits or [])
    }
    hits = []
    for action in all_actions:
        if action.get("decision") != "revised":
            continue
        seg_id = action.get("segment_id", "")
        source_term = action.get("source_term", "")
        after = action.get("after", "")
        if not seg_id or not source_term or not after:
            continue
        segment = segments_by_id.get(seg_id)
        if segment is None:
            continue
        # 在英文原文里定位 source_term（不区分大小写）
        src_lower = segment.text.lower()
        term_lower = source_term.lower()
        pos = src_lower.find(term_lower)
        if pos < 0:
            continue
        hit = TermHit(
            segment_id=seg_id,
            source=source_term,
            target=after,
            start=pos,
            end=pos + len(source_term),
            direction="en_to_zh",
            glossary_rows=rows_by_term.get((seg_id, source_term), []),
        )
        hits.append(hit)
    return hits
