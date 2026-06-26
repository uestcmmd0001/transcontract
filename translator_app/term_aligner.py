"""term_aligner.py — 词表对齐阶段（后验模式 align）

对每个 segment 的中间译文，找出词表命中项被翻译成了什么，
与词表目标比对，生成 TermCorrection 列表及 needs_rewrite 标记。
"""

from typing import Dict, List, Optional

from .models import AlignmentResult, IntermediateTranslation, TermCorrection, TermHit
from .term_verifier import _contains_target


def align_segment(
    intermediate: IntermediateTranslation,
    hits: List[TermHit],
) -> AlignmentResult:
    """对单个 segment 做词表对齐，返回 AlignmentResult。"""
    corrections = []
    for hit in hits:
        intermediate_rendering = _find_rendering(intermediate, hit)
        already_correct = _contains_target(intermediate.text, hit.target)
        needs_rewrite = not already_correct
        corrections.append(
            TermCorrection(
                segment_id=hit.segment_id,
                source_term=hit.source,
                glossary_target=hit.target,
                intermediate_rendering=intermediate_rendering,
                policy_level=getattr(hit, "policy_level", "hard"),
                needs_rewrite=needs_rewrite,
                glossary_rows=list(hit.glossary_rows),
            )
        )
        status = "needs_rewrite" if needs_rewrite else "already_ok"
        src_preview = hit.source[:30]
        if needs_rewrite:
            rendering_str = f'"{intermediate_rendering}"' if intermediate_rendering else "(unknown)"
            print(f"  [align] {hit.segment_id} \"{src_preview}\": 中间译文用{rendering_str}，词表要求\"{hit.target}\" → {status}")
        else:
            print(f"  [align] {hit.segment_id} \"{src_preview}\": 已自然使用\"{hit.target}\" → {status}")
    return AlignmentResult(segment_id=intermediate.segment_id, corrections=corrections)


def align_all(
    intermediates: List[IntermediateTranslation],
    all_hits: List[TermHit],
) -> List[AlignmentResult]:
    """对所有 segments 做词表对齐，打印汇总统计。"""
    hits_by_segment: Dict[str, List[TermHit]] = {}
    for hit in all_hits:
        hits_by_segment.setdefault(hit.segment_id, []).append(hit)

    results = []
    for intermediate in intermediates:
        seg_hits = hits_by_segment.get(intermediate.segment_id, [])
        result = align_segment(intermediate, seg_hits)
        results.append(result)

    needs_rewrite_count = sum(1 for r in results if r.has_rewrite_needed)
    pass_through_count = len(results) - needs_rewrite_count
    print(f"  [align] 需 Pass 2: {needs_rewrite_count} 段 / 直接通过: {pass_through_count} 段")
    return results


def _find_rendering(
    intermediate: IntermediateTranslation,
    hit: TermHit,
) -> Optional[str]:
    """找出中间译文中该英文词实际被翻译成了什么。

    策略：
    1. 优先从 LLM 自报的 term_map 中查找（key 为小写英文原词）。
    2. term_map 缺失时返回 None（align 仍可通过 _contains_target 判断正确性，
       只是 audit 中 intermediate_rendering 字段为空）。
    """
    if not intermediate.term_map:
        return None
    source_lower = hit.source.lower().strip()
    if source_lower in intermediate.term_map:
        return intermediate.term_map[source_lower]
    # 尝试归一化匹配（去连字符、多空格）
    normalized = " ".join(source_lower.replace("-", " ").split())
    for key, value in intermediate.term_map.items():
        norm_key = " ".join(key.replace("-", " ").split())
        if norm_key == normalized:
            return value
    return None
