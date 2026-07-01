import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Union

from .artifacts import ArtifactStore, RunInfo
from .audit_collector import collect_audit, collect_posterior_audit
from .audit_export import export_audit_xlsx
from .chunker import blocks_to_segments
from .config import load_config
from .docx_reader import read_docx_blocks
from .docx_writer import write_bilingual_docx
from .glossary import load_glossary
from .lang_detect import detect_direction
from .lang_detect import LanguageDetection
from .models import Block, FilteredTermHit, IntermediateTranslation, Segment, TermHit, TranslationResult
from .post_editor import run_posterior_pass, build_pass2_term_hits
from .term_aligner import align_all
from .term_coverage import find_compound_coverage_gaps
from .term_policy import SoftTermHit, apply_term_policy
from .term_verifier import correct_missing_terms
from .translator import create_translator


STAGE_LABELS = {
    "extract": "正在提取文档内容",
    "detect": "正在识别语言方向",
    "chunk": "正在切分段落",
    "glossary": "正在匹配术语",
    "translate_free": "正在进行自由翻译",
    "align": "正在对齐术语",
    "term_rewrite": "正在润色术语",
    "translate": "正在翻译",
    "validate": "正在校验术语",
    "audit": "正在生成审计报告",
    "output": "正在生成双语文档",
}


@dataclass
class PipelineContext:
    run: RunInfo
    store: ArtifactStore
    config: object
    translator: object
    provider: str
    input_docx: Path
    glossary_xlsx: Path
    output_docx: Path
    layout: str
    report_stage: object
    reuse_until: int
    plan: list


@dataclass
class CommonStageResult:
    blocks: list
    direction: LanguageDetection
    segments: list
    hits: list
    soft_hits: list
    filtered_hits: list
    coverage_gaps: list


def run_pipeline(
    input_docx: Union[str, Path],
    glossary_xlsx: Union[str, Path],
    output_docx: Union[str, Path],
    provider: str = "mock",
    protocol: str = None,
    runs_dir: Union[str, Path] = "runs",
    resume: str = None,
    from_stage: str = None,
    translator_override=None,
    max_segments: int = None,
    layout: str = "column",
    progress_callback=None,
    term_mode: str = "prior",
) -> RunInfo:
    input_docx = Path(input_docx)
    glossary_xlsx = Path(glossary_xlsx)
    output_docx = Path(output_docx)
    plan = _stage_plan(term_mode)

    def _report(stage: str) -> None:
        if progress_callback is None:
            return
        position = _stage_index(stage, plan) + 1
        try:
            progress_callback(f"{STAGE_LABELS[stage]}... ({position}/{len(plan)})")
        except Exception:  # progress reporting must never break the pipeline
            pass

    store = ArtifactStore(Path(runs_dir))
    run = store.get_run(resume) if resume else store.create_run(input_docx.name)
    if resume and from_stage is None:
        from_stage = _infer_resume_stage(store.read_manifest(run.run_id), plan)
    if from_stage:
        store.update_stage(run.run_id, "from_stage", from_stage)
    config = load_config()

    input_dir = run.path / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(input_docx, input_dir / input_docx.name)
    shutil.copy2(glossary_xlsx, input_dir / glossary_xlsx.name)

    reuse_until = _stage_index(from_stage, plan) if from_stage else -1

    if protocol and provider in config.providers:
        config.providers[provider].protocol = protocol
    translator = translator_override or create_translator(provider, config=config)
    context = PipelineContext(
        run=run,
        store=store,
        config=config,
        translator=translator,
        provider=provider,
        input_docx=input_docx,
        glossary_xlsx=glossary_xlsx,
        output_docx=output_docx,
        layout=layout,
        report_stage=_report,
        reuse_until=reuse_until,
        plan=plan,
    )

    common = _run_common_stages(context, max_segments=max_segments)
    if term_mode == "posterior":
        return _run_posterior_pipeline(context, common)
    return _run_prior_pipeline(context, common)


def _run_common_stages(context: PipelineContext, max_segments: int = None) -> CommonStageResult:
    run = context.run
    store = context.store
    config = context.config
    input_docx = context.input_docx
    glossary_xlsx = context.glossary_xlsx
    layout = context.layout
    reuse_until = context.reuse_until
    plan = context.plan
    _report = context.report_stage

    _report("extract")
    if _should_reuse("extract", reuse_until, plan):
        blocks = [_block_from_dict(item) for item in store.read_json(run, "01_extracted/blocks.json")]
        store.update_stage(run.run_id, "extract", "reused")
    else:
        blocks = read_docx_blocks(input_docx)
        store.append_run_log(run.run_id, f"extract blocks={len(blocks)}")
        store.update_stage(run.run_id, "extract", "done")
        store.write_json(run, "01_extracted/blocks.json", [block.to_dict() for block in blocks], stage="extract")

    _report("detect")
    if _should_reuse("detect", reuse_until, plan):
        direction = LanguageDetection(**store.read_json(run, "02_detect/direction.json"))
        store.update_stage(run.run_id, "detect", "reused")
    else:
        full_text = "\n".join(block.text for block in blocks)
        direction = detect_direction(full_text)
        store.append_run_log(run.run_id, f"detect direction={direction.direction}")
        store.update_stage(run.run_id, "detect", "done")
        store.write_json(run, "02_detect/direction.json", direction.to_dict(), stage="detect")

    _report("chunk")
    if _should_reuse("chunk", reuse_until, plan):
        segments = [Segment(**item) for item in store.read_json(run, "04_chunks/chunks.json")]
        store.update_stage(run.run_id, "chunk", "reused")
    else:
        segments = blocks_to_segments(blocks)
        if max_segments is not None:
            segments = segments[:max_segments]
        store.append_run_log(run.run_id, f"chunk segments={len(segments)}")
        store.update_stage(run.run_id, "chunk", "done")
        store.write_json(run, "04_chunks/chunks.json", [segment.to_dict() for segment in segments], stage="chunk")

    _report("glossary")
    if _should_reuse("glossary", reuse_until, plan):
        hits = [TermHit(**item) for item in store.read_json(run, "03_glossary/term_hits.json")]
        soft_hits = [SoftTermHit(**item) for item in _read_optional_json(store, run, "03_glossary/soft_term_hits.json")]
        filtered_hits = [
            FilteredTermHit(**item) for item in store.read_json(run, "03_glossary/filtered_term_hits.json")
        ]
        coverage_gaps = _read_optional_json(store, run, "03_glossary/term_coverage_gaps.json")
        store.update_stage(run.run_id, "glossary", "reused")
    else:
        glossary = load_glossary(glossary_xlsx, cache_dir=config.cache_dir)
        raw_hits = []
        filtered_hits = []
        for segment in segments:
            if layout == "mixed-bilingual":
                # 混合文档：只对中文段按 zh_to_en 召回中文术语；英文段不翻译、不召回。
                seg_dir = detect_direction(segment.text).direction
                if seg_dir != "zh_to_en":
                    continue
                match_dir = "zh_to_en"
            else:
                match_dir = direction.direction
            match_result = glossary.match_with_audit(segment.text, match_dir, segment.id)
            raw_hits.extend(match_result.accepted)
            filtered_hits.extend(match_result.filtered)
        policy = apply_term_policy(raw_hits)
        hits = policy.hard_terms
        soft_hits = policy.soft_terms
        filtered_hits.extend(policy.filtered_terms)
        coverage_gaps = find_compound_coverage_gaps(segments, soft_hits)
        store.append_run_log(run.run_id, f"glossary hits={len(hits)} soft={len(soft_hits)} filtered={len(filtered_hits)}")
        store.update_stage(run.run_id, "glossary", "done")
        store.write_json(run, "03_glossary/term_hits.json", [hit.to_dict() for hit in hits], stage="glossary")
        store.write_json(
            run,
            "03_glossary/soft_term_hits.json",
            [hit.to_dict() for hit in soft_hits],
            stage="glossary",
        )
        store.write_json(
            run,
            "03_glossary/filtered_term_hits.json",
            [hit.to_dict() for hit in filtered_hits],
            stage="glossary",
        )
        store.write_json(run, "03_glossary/term_coverage_gaps.json", coverage_gaps, stage="glossary")
        store.write_json(run, "03_glossary/low_quality_terms.json", glossary.low_quality_report(), stage="glossary")

    return CommonStageResult(
        blocks=blocks,
        direction=direction,
        segments=segments,
        hits=hits,
        soft_hits=soft_hits,
        filtered_hits=filtered_hits,
        coverage_gaps=coverage_gaps,
    )


def _run_prior_pipeline(context: PipelineContext, common: CommonStageResult) -> RunInfo:
    run = context.run
    store = context.store
    config = context.config
    translator = context.translator
    provider = context.provider
    input_docx = context.input_docx
    glossary_xlsx = context.glossary_xlsx
    output_docx = context.output_docx
    layout = context.layout
    reuse_until = context.reuse_until
    plan = context.plan
    _report = context.report_stage
    blocks = common.blocks
    direction = common.direction
    segments = common.segments
    hits = common.hits
    soft_hits = common.soft_hits
    filtered_hits = common.filtered_hits

    _report("translate")
    if _should_reuse("translate", reuse_until, plan):
        translations = [
            TranslationResult(**item) for item in store.read_jsonl(run, "05_translate/translations.jsonl")
        ]
        prompt_terms = store.read_json(run, "05_translate/prompt_terms.json")
        store.update_stage(run.run_id, "translate", "reused")
    else:
        if provider in config.providers:
            store.record_provider(run.run_id, config.providers[provider])
        prompt_hits = _with_policy_levels(hits, "hard") + _with_policy_levels(soft_hits, "soft")
        translations = _translate_for_layout(translator, segments, direction.direction, prompt_hits, layout)
        prompt_terms = list(getattr(translator, "prompt_terms", []))
        store.append_run_log(run.run_id, f"translate segments={len(translations)}")
        store.update_stage(run.run_id, "translate", "done")
        store.write_jsonl(run, "05_translate/translations.jsonl", [item.to_dict() for item in translations], stage="translate")
        store.write_json(run, "05_translate/prompt_terms.json", prompt_terms, stage="translate")
        failed = [item.to_dict() for item in translations if item.raw_status == "failed"]
        store.write_json(run, "05_translate/failed_segments.json", failed, stage="translate")

    _report("validate")
    if _should_reuse("validate", reuse_until, plan):
        from .term_verifier import TermVerificationReport

        report_data = store.read_json(run, "06_validate/term_report.json")
        report = TermVerificationReport(
            total_hits=report_data["total_hits"],
            missing=[TermHit(**item) for item in report_data.get("missing", [])],
            correction_count=report_data.get("correction_count", 0),
            correction_failed_count=report_data.get("correction_failed_count", 0),
            corrected_term_count=report_data.get("corrected_term_count", 0),
            correction_still_missing_count=report_data.get("correction_still_missing_count", 0),
            missing_before_correction=[
                TermHit(**item) for item in report_data.get("missing_before_correction", [])
            ],
        )
        store.update_stage(run.run_id, "validate", "reused")
    else:
        translations, report = correct_missing_terms(translations, hits, direction.direction, translator)
        if report.correction_count:
            store.write_jsonl(run, "05_translate/translations.jsonl", [item.to_dict() for item in translations], stage="translate")
        store.append_run_log(
            run.run_id,
            f"validate missing={report.missing_count} corrected={report.correction_count} correction_failed={report.correction_failed_count}",
        )
        store.update_stage(run.run_id, "validate", "done")
        store.write_json(run, "06_validate/term_report.json", report.to_dict(), stage="validate")
        _write_term_audit(store, run, hits, translations, report)

    _report("audit")
    if _should_reuse("audit", reuse_until, plan):
        store.read_json(run, "07_audit/audit_summary.json")
        store.update_stage(run.run_id, "audit", "reused")
    else:
        audit = collect_audit(hits + soft_hits, prompt_terms, translations, report, filtered_hits)
        audit_dir = run.path / "07_audit"
        exported = export_audit_xlsx(glossary_xlsx, audit_dir, audit)
        store.write_json(
            run,
            "07_audit/audit_summary.json",
            {
                "occurrence_count": len(audit.occurrences),
                "entry_count": len(audit.entries),
            },
            stage="audit",
        )
        store.record_artifact(run.run_id, "audit", "07_audit/term_audit.xlsx", exported["term_audit"])
        store.record_artifact(
            run.run_id,
            "audit",
            "07_audit/glossary_highlighted.xlsx",
            exported["glossary_highlighted"],
        )
        store.append_run_log(run.run_id, f"audit occurrences={len(audit.occurrences)} entries={len(audit.entries)}")
        store.update_stage(run.run_id, "audit", "done")

    _report("output")
    output_dir = run.path / "07_output"
    output_dir.mkdir(parents=True, exist_ok=True)
    delivery_dir = output_dir / "delivery"
    review_dir = output_dir / "review"
    delivery_dir.mkdir(parents=True, exist_ok=True)
    review_dir.mkdir(parents=True, exist_ok=True)
    structure_report_path = delivery_dir / "structure_report.json"
    review_structure_report_path = review_dir / "structure_report_aligned.json"
    marked_output_docx = _marked_output_path(output_docx)
    review_output_docx = output_docx.with_name(f"{output_docx.stem}_aligned{output_docx.suffix}")
    review_marked_output_docx = output_docx.with_name(f"{output_docx.stem}_aligned_marked{output_docx.suffix}")
    markable_terms = hits + soft_hits
    writer_direction = "mixed" if layout == "mixed-bilingual" else direction.direction
    write_bilingual_docx(
        output_docx,
        blocks,
        segments,
        translations,
        writer_direction,
        structure_report_path=structure_report_path,
        template_docx_path=input_docx,
        layout=layout,
    )
    write_bilingual_docx(
        marked_output_docx,
        blocks,
        segments,
        translations,
        writer_direction,
        template_docx_path=input_docx,
        mark_terms=markable_terms,
        layout=layout,
    )
    write_bilingual_docx(
        review_output_docx,
        blocks,
        segments,
        translations,
        writer_direction,
        structure_report_path=review_structure_report_path,
        template_docx_path=input_docx,
        layout="aligned-table",
    )
    write_bilingual_docx(
        review_marked_output_docx,
        blocks,
        segments,
        translations,
        writer_direction,
        template_docx_path=input_docx,
        mark_terms=markable_terms,
        layout="aligned-table",
    )
    delivery_plain = delivery_dir / "bilingual.docx"
    delivery_marked = delivery_dir / "bilingual_marked.docx"
    review_plain = review_dir / "bilingual_aligned.docx"
    review_marked = review_dir / "bilingual_aligned_marked.docx"
    shutil.copy2(output_docx, delivery_plain)
    shutil.copy2(marked_output_docx, delivery_marked)
    shutil.copy2(review_output_docx, review_plain)
    shutil.copy2(review_marked_output_docx, review_marked)
    shutil.copy2(output_docx, output_dir / "bilingual.docx")
    shutil.copy2(marked_output_docx, output_dir / "bilingual_marked.docx")
    shutil.copy2(review_output_docx, output_dir / "bilingual_aligned.docx")
    shutil.copy2(review_marked_output_docx, output_dir / "bilingual_aligned_marked.docx")
    shutil.copy2(structure_report_path, output_dir / "structure_report.json")
    shutil.copy2(review_structure_report_path, output_dir / "structure_report_aligned.json")
    store.record_artifact(run.run_id, "output", "07_output/delivery/bilingual.docx", delivery_plain)
    store.record_artifact(
        run.run_id,
        "output",
        "07_output/delivery/bilingual_marked.docx",
        delivery_marked,
    )
    store.record_artifact(run.run_id, "output", "07_output/review/bilingual_aligned.docx", review_plain)
    store.record_artifact(
        run.run_id,
        "output",
        "07_output/review/bilingual_aligned_marked.docx",
        review_marked,
    )
    store.record_artifact(
        run.run_id,
        "output",
        "07_output/delivery/structure_report.json",
        structure_report_path,
    )
    store.record_artifact(
        run.run_id,
        "output",
        "07_output/review/structure_report_aligned.json",
        review_structure_report_path,
    )
    store.update_stage(run.run_id, "output", "done")
    return run


def _run_posterior_pipeline(context: PipelineContext, common: CommonStageResult) -> RunInfo:
    """后验模式子流程：translate_free → align → term_rewrite → audit → output。"""
    run = context.run
    store = context.store
    config = context.config
    translator = context.translator
    provider = context.provider
    input_docx_path = context.input_docx
    glossary_xlsx = context.glossary_xlsx
    output_docx = context.output_docx
    layout = context.layout
    report_stage = context.report_stage
    reuse_until = context.reuse_until
    plan = context.plan
    blocks = common.blocks
    direction = common.direction
    segments = common.segments
    hits = common.hits
    soft_hits = common.soft_hits
    filtered_hits = common.filtered_hits

    try:
        report_stage("translate_free")
        print("\n[posterior] === Pass 1: 自由翻译 ===")
        if _should_reuse("translate_free", reuse_until, plan):
            intermediates = [
                IntermediateTranslation(**item)
                for item in store.read_jsonl(run, "05_translate_free/translations.jsonl")
            ]
            store.update_stage(run.run_id, "translate_free", "reused")
        else:
            if provider in config.providers:
                store.record_provider(run.run_id, config.providers[provider])
            if hasattr(translator, "translate_free_segments"):
                intermediates = translator.translate_free_segments(list(segments), direction.direction)
                store.update_stage_metadata(
                    run.run_id,
                    "translate_free",
                    posterior_capability="native",
                    supports_translate_free=True,
                )
            else:
                raw = translator.translate_segments(list(segments), direction.direction, [])
                intermediates = [
                    IntermediateTranslation(
                        segment_id=r.segment_id, text=r.text, provider=r.provider,
                        model=r.model, raw_status=r.raw_status,
                    )
                    for r in raw
                ]
                store.update_stage_metadata(
                    run.run_id,
                    "translate_free",
                    posterior_capability="degraded",
                    supports_translate_free=False,
                    degraded_reason="translator lacks translate_free_segments; used translate_segments with empty term list, so term_map is unavailable",
                )
            store.write_jsonl(
                run, "05_translate_free/translations.jsonl",
                [i.to_dict() for i in intermediates], stage="translate_free",
            )
            failed_free = [i.to_dict() for i in intermediates if i.raw_status == "failed"]
            store.write_json(run, "05_translate_free/failed_segments.json", failed_free, stage="translate_free")
            store.append_run_log(run.run_id, f"translate_free segments={len(intermediates)}")
            store.update_stage(run.run_id, "translate_free", "done")
    except Exception:
        store.update_stage(run.run_id, "translate_free", "failed")
        raise

    all_hits = list(hits) + list(soft_hits)
    report_stage("align")
    print("\n[posterior] === 词表对齐 ===")
    try:
        if _should_reuse("align", reuse_until, plan):
            from .models import AlignmentResult, TermCorrection
            alignments = [
                AlignmentResult(
                    segment_id=item["segment_id"],
                    corrections=[TermCorrection(**correction) for correction in item.get("corrections", [])],
                )
                for item in store.read_jsonl(run, "06_align/term_corrections.jsonl")
            ]
            store.update_stage(run.run_id, "align", "reused")
        else:
            alignments = align_all(intermediates, all_hits)
            store.write_jsonl(run, "06_align/term_corrections.jsonl", [a.to_dict() for a in alignments], stage="align")
            needs_rewrite_count = sum(1 for a in alignments if a.has_rewrite_needed)
            store.write_json(run, "06_align/align_summary.json", {
                "total_segments": len(alignments),
                "needs_rewrite": needs_rewrite_count,
                "pass_through": len(alignments) - needs_rewrite_count,
            }, stage="align")
            store.update_stage(run.run_id, "align", "done")
    except Exception:
        store.update_stage(run.run_id, "align", "failed")
        raise

    report_stage("term_rewrite")
    print("\n[posterior] === Pass 2: 术语润色 ===")
    original_segments = list(segments)
    try:
        if _should_reuse("term_rewrite", reuse_until, plan):
            final_translations = [
                TranslationResult(**item)
                for item in store.read_jsonl(run, "06_post_rewrite/revised_translations.jsonl")
            ]
            all_actions = store.read_jsonl(run, "06_post_rewrite/revision_actions.jsonl")
            store.update_stage(run.run_id, "term_rewrite", "reused")
        else:
            final_translations, all_actions = run_posterior_pass(
                translator, intermediates, alignments, original_segments, direction.direction,
            )
            store.write_jsonl(run, "06_post_rewrite/revised_translations.jsonl", [t.to_dict() for t in final_translations], stage="term_rewrite")
            store.write_jsonl(run, "06_post_rewrite/revision_actions.jsonl", all_actions, stage="term_rewrite")
            skipped = [s.id for s in original_segments if not any(
                a for a in alignments if a.segment_id == s.id and a.has_rewrite_needed
            )]
            store.write_json(run, "06_post_rewrite/skipped_segments.json", skipped, stage="term_rewrite")
            store.append_run_log(run.run_id, f"term_rewrite final={len(final_translations)} actions={len(all_actions)}")
            store.update_stage(run.run_id, "term_rewrite", "done")
    except Exception:
        store.update_stage(run.run_id, "term_rewrite", "failed")
        raise

    report_stage("audit")
    try:
        if _should_reuse("audit", reuse_until, plan):
            store.read_json(run, "07_audit/audit_summary.json")
            store.update_stage(run.run_id, "audit", "reused")
        else:
            audit = collect_posterior_audit(list(hits) + list(soft_hits), all_actions, final_translations, list(filtered_hits))
            audit_dir = run.path / "07_audit"
            exported = export_audit_xlsx(glossary_xlsx, audit_dir, audit)
            store.write_json(run, "07_audit/audit_summary.json", {
                "occurrence_count": len(audit.occurrences),
                "entry_count": len(audit.entries),
            }, stage="audit")
            store.record_artifact(run.run_id, "audit", "07_audit/term_audit.xlsx", exported["term_audit"])
            highlighted_relative = exported["glossary_highlighted"].relative_to(run.path).as_posix()
            store.record_artifact(run.run_id, "audit", highlighted_relative, exported["glossary_highlighted"])
            store.update_stage(run.run_id, "audit", "done")
    except Exception:
        store.update_stage(run.run_id, "audit", "failed")
        raise

    report_stage("output")
    print("\n[posterior] === 生成双语文档 ===")
    store.update_stage(run.run_id, "output", "running")
    try:
        output_dir = run.path / "07_output"
        output_dir.mkdir(parents=True, exist_ok=True)
        delivery_dir = output_dir / "delivery"
        review_dir = output_dir / "review"
        work_dir = output_dir / "work"
        delivery_dir.mkdir(parents=True, exist_ok=True)
        review_dir.mkdir(parents=True, exist_ok=True)
        work_dir.mkdir(parents=True, exist_ok=True)
        structure_report_path = delivery_dir / "structure_report.json"
        review_structure_report_path = review_dir / "structure_report_aligned.json"
        plain_work_docx = work_dir / "bilingual.docx"
        marked_work_docx = work_dir / "bilingual_marked.docx"
        review_work_docx = work_dir / "bilingual_aligned.docx"
        review_marked_work_docx = work_dir / "bilingual_aligned_marked.docx"
        pass1_work_docx = work_dir / "bilingual_pass1.docx"
        pass2_marked_work_docx = work_dir / "bilingual_pass2_marked.docx"
        markable_terms = list(hits) + list(soft_hits)
        writer_direction = "mixed" if layout == "mixed-bilingual" else direction.direction
        template_docx_path = input_docx_path

        pass1_translations = [
            TranslationResult(
                segment_id=i.segment_id,
                text=i.text,
                provider=i.provider,
                model=i.model,
                raw_status=i.raw_status,
            )
            for i in intermediates
        ]
        write_bilingual_docx(pass1_work_docx, blocks, original_segments, pass1_translations, writer_direction, template_docx_path=template_docx_path, layout=layout)
        delivery_pass1 = delivery_dir / "bilingual_pass1.docx"
        shutil.copy2(pass1_work_docx, delivery_pass1)
        shutil.copy2(pass1_work_docx, output_docx.parent / "pass1_bilingual.docx")
        print(f"  [Pass 1] 中间译文双语文档: {delivery_pass1}")

        pass2_hits = build_pass2_term_hits(all_actions, original_segments, markable_terms)
        write_bilingual_docx(pass2_marked_work_docx, blocks, original_segments, final_translations, writer_direction, template_docx_path=template_docx_path, mark_terms=pass2_hits, layout=layout)
        delivery_pass2_marked = delivery_dir / "bilingual_pass2_marked.docx"
        shutil.copy2(pass2_marked_work_docx, delivery_pass2_marked)
        shutil.copy2(pass2_marked_work_docx, output_docx.parent / "pass2_bilingual_marked.docx")
        print(f"  [Pass 2] 高亮文档 ({len(pass2_hits)} 处标记): {delivery_pass2_marked}")

        for out_path, mark_terms, struct_path, out_layout in [
            (plain_work_docx, None, structure_report_path, layout),
            (marked_work_docx, markable_terms, None, layout),
            (review_work_docx, None, review_structure_report_path, "aligned-table"),
            (review_marked_work_docx, markable_terms, None, "aligned-table"),
        ]:
            write_bilingual_docx(
                out_path, blocks, original_segments, final_translations, writer_direction,
                structure_report_path=struct_path,
                template_docx_path=template_docx_path,
                mark_terms=mark_terms,
                layout=out_layout,
            )

        delivery_plain = delivery_dir / "bilingual.docx"
        review_plain = review_dir / "bilingual_aligned.docx"
        review_marked = review_dir / "bilingual_aligned_marked.docx"
        shutil.copy2(plain_work_docx, delivery_plain)
        shutil.copy2(review_work_docx, review_plain)
        shutil.copy2(review_marked_work_docx, review_marked)
        store.record_artifact(run.run_id, "output", "07_output/delivery/bilingual.docx", delivery_plain)
        store.record_artifact(run.run_id, "output", "07_output/review/bilingual_aligned.docx", review_plain)
        store.record_artifact(run.run_id, "output", "07_output/review/bilingual_aligned_marked.docx", review_marked)
        store.record_artifact(run.run_id, "output", "07_output/delivery/bilingual_pass1.docx", delivery_pass1)
        store.record_artifact(run.run_id, "output", "07_output/delivery/bilingual_pass2_marked.docx", delivery_pass2_marked)
        if structure_report_path.exists():
            store.record_artifact(run.run_id, "output", "07_output/delivery/structure_report.json", structure_report_path)
        if review_structure_report_path.exists():
            store.record_artifact(run.run_id, "output", "07_output/review/structure_report_aligned.json", review_structure_report_path)
        store.update_stage(run.run_id, "output", "done")
    except Exception:
        store.update_stage(run.run_id, "output", "failed")
        raise
    return run


STAGES = ["extract", "detect", "chunk", "glossary", "translate", "validate", "audit", "output"]
POSTERIOR_STAGES = ["extract", "detect", "chunk", "glossary", "translate_free", "align", "term_rewrite", "audit", "output"]


def _stage_plan(term_mode: str):
    return POSTERIOR_STAGES if term_mode == "posterior" else STAGES


def _stage_index(stage: str, plan=None) -> int:
    active_plan = plan or STAGES
    if stage in active_plan:
        return active_plan.index(stage)
    raise ValueError(f"Unknown stage: {stage}")


def _should_reuse(stage: str, from_index: int, plan=None) -> bool:
    return 0 <= _stage_index(stage, plan) < from_index


def _marked_output_path(output_docx: Path) -> Path:
    return output_docx.with_name(f"{output_docx.stem}_marked{output_docx.suffix}")


def _infer_resume_stage(manifest, plan=None) -> str:
    stages = manifest.get("stages", {})
    active_plan = plan or STAGES
    for stage in active_plan:
        if stages.get(stage, {}).get("status") == "failed":
            return stage
    return "output"


def _block_from_dict(data) -> Block:
    children = [_block_from_dict(child) for child in data.get("children", [])]
    return Block(
        id=data["id"],
        type=data["type"],
        text=data["text"],
        style=data.get("style", ""),
        position_path=data.get("position_path", ""),
        children=children,
        rows=data.get("rows", 0),
        cols=data.get("cols", 0),
    )


def _read_optional_json(store: ArtifactStore, run: RunInfo, relative_path: str):
    path = run.path / relative_path
    if not path.exists():
        return []
    return store.read_json(run, relative_path)


def _translate_for_layout(translator, segments, direction: str, prompt_hits, layout: str):
    if layout != "mixed-bilingual":
        return translator.translate_segments(segments, direction, prompt_hits)
    segment_list = list(segments)
    # 混合文档：只翻译中文段（zh_to_en）；英文段原样保留，不参与翻译。
    zh_group = [s for s in segment_list if detect_direction(s.text).direction == "zh_to_en"]
    if not zh_group:
        return []
    zh_ids = {s.id for s in zh_group}
    zh_hits = [
        hit for hit in prompt_hits
        if hit.segment_id in zh_ids and getattr(hit, "direction", "zh_to_en") == "zh_to_en"
    ]
    results = translator.translate_segments(zh_group, "zh_to_en", zh_hits)
    by_id = {r.segment_id: r for r in results}
    return [by_id[s.id] for s in segment_list if s.id in by_id]


def _with_policy_levels(hits, policy_level: str):
    for hit in hits:
        setattr(hit, "policy_level", policy_level)
    return list(hits)


def _write_term_audit(store: ArtifactStore, run: RunInfo, hits, translations, report) -> None:
    by_segment = {item.segment_id: item for item in translations}
    rows = []
    for hit in hits:
        result = by_segment.get(hit.segment_id)
        present = result is not None and _contains_target(result.text, hit.target)
        rows.append(
            {
                "segment_id": hit.segment_id,
                "source_term": hit.source,
                "expected_target": hit.target,
                "source_snippet": hit.source,
                "glossary_rows": ",".join(str(item) for item in hit.glossary_rows),
                "in_prompt": True,
                "matched_before_translation": True,
                "present_after_translation": present,
                "corrected": report.correction_count > 0,
                "final_status": "present" if present else "missing",
            }
        )
    store.write_jsonl(run, "06_validate/term_audit.jsonl", rows, stage="validate")
    _write_term_audit_xlsx(run, rows, store)


def _write_term_audit_xlsx(run: RunInfo, rows, store: ArtifactStore) -> None:
    try:
        from openpyxl import Workbook
    except Exception:
        return
    workbook = Workbook()
    sheet = workbook.active
    headers = [
        "segment_id",
        "source_term",
        "expected_target",
        "source_snippet",
        "glossary_rows",
        "in_prompt",
        "matched_before_translation",
        "present_after_translation",
        "corrected",
        "final_status",
    ]
    sheet.append(headers)
    for row in rows:
        sheet.append([row.get(header) for header in headers])
    path = run.path / "06_validate" / "term_audit.xlsx"
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)
    store.record_artifact(run.run_id, "validate", "06_validate/term_audit.xlsx", path)


def _contains_target(text: str, target: str) -> bool:
    if any("\u4e00" <= ch <= "\u9fff" for ch in target):
        return target in text
    import re

    from .glossary import normalize_english

    normalized_text = normalize_english(text)
    normalized_target = normalize_english(target)
    pattern = r"(?<![a-z0-9])" + re.escape(normalized_target) + r"(?![a-z0-9])"
    return re.search(pattern, normalized_text) is not None
