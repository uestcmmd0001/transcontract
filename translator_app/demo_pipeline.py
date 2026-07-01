import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Union

from .artifacts import ArtifactStore
from .chunker import blocks_to_segments
from .config import load_config
from .docx_reader import read_docx_blocks
from .docx_writer import write_bilingual_docx
from .lang_detect import detect_direction
from .models import TranslationResult
from .pipeline import run_pipeline
from .translator import create_translator


@dataclass
class DemoPipelineResult:
    direction: str
    output_dir: Path
    prior_run_id: str
    posterior_run_id: str
    free_run_id: str
    outputs: dict


def run_demo_pipeline(
    input_docx: Union[str, Path],
    glossary_path: Union[str, Path],
    output_dir: Union[str, Path],
    provider: str = "mock",
    protocol: str = None,
    runs_dir: Union[str, Path] = None,
    translator_override=None,
    translator_factory: Callable[[], object] = None,
    max_segments: int = None,
) -> DemoPipelineResult:
    """Run the leadership demo workflow: prior, posterior, and free translation."""
    input_docx = Path(input_docx)
    glossary_path = Path(glossary_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    internal_root = Path(runs_dir) if runs_dir is not None else output_dir / "internal"
    internal_root.mkdir(parents=True, exist_ok=True)

    direction = _detect_document_direction(input_docx)

    prior_run = run_pipeline(
        input_docx=input_docx,
        glossary_xlsx=glossary_path,
        output_docx=internal_root / "prior_output.docx",
        provider=provider,
        protocol=protocol,
        runs_dir=internal_root / "prior",
        translator_override=_new_translator(provider, translator_override, translator_factory),
        max_segments=max_segments,
        term_mode="prior",
    )
    prior_delivery = prior_run.path / "07_output" / "delivery" / "bilingual_marked.docx"
    prior_top = output_dir / "prior_bilingual_marked.docx"
    shutil.copy2(prior_delivery, prior_top)

    posterior_run = run_pipeline(
        input_docx=input_docx,
        glossary_xlsx=glossary_path,
        output_docx=internal_root / "posterior_output.docx",
        provider=provider,
        protocol=protocol,
        runs_dir=internal_root / "posterior",
        translator_override=_new_translator(provider, translator_override, translator_factory),
        max_segments=max_segments,
        term_mode="posterior",
    )
    posterior_delivery = posterior_run.path / "07_output" / "delivery" / "bilingual_pass2_marked.docx"
    posterior_top = output_dir / "posterior_bilingual_marked.docx"
    shutil.copy2(posterior_delivery, posterior_top)

    free_run = _run_free_pipeline(
        input_docx=input_docx,
        output_docx=output_dir / "free_bilingual.docx",
        provider=provider,
        protocol=protocol,
        runs_dir=internal_root / "free",
        translator=_new_translator(provider, translator_override, translator_factory),
        max_segments=max_segments,
    )

    outputs = {
        "prior": str(prior_top),
        "posterior": str(posterior_top),
        "free": str(output_dir / "free_bilingual.docx"),
    }
    manifest = {
        "input": str(input_docx),
        "glossary": str(glossary_path),
        "direction": direction,
        "outputs": outputs,
        "runs": {
            "prior": prior_run.run_id,
            "posterior": posterior_run.run_id,
            "free": free_run.run_id,
        },
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    return DemoPipelineResult(
        direction=direction,
        output_dir=output_dir,
        prior_run_id=prior_run.run_id,
        posterior_run_id=posterior_run.run_id,
        free_run_id=free_run.run_id,
        outputs=outputs,
    )


def _new_translator(provider: str, translator_override, translator_factory):
    if translator_factory is not None:
        return translator_factory()
    if translator_override is not None:
        return translator_override
    return create_translator(provider)


def _detect_document_direction(input_docx: Path) -> str:
    blocks = read_docx_blocks(input_docx)
    full_text = "\n".join(block.text for block in blocks)
    return detect_direction(full_text).direction


def _run_free_pipeline(
    input_docx: Path,
    output_docx: Path,
    provider: str,
    protocol: str,
    runs_dir: Path,
    translator,
    max_segments: int = None,
):
    config = load_config()
    if protocol and provider in config.providers:
        config.providers[provider].protocol = protocol
    store = ArtifactStore(runs_dir)
    run = store.create_run(input_docx.name)
    input_dir = run.path / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(input_docx, input_dir / input_docx.name)
    if provider in config.providers:
        store.record_provider(run.run_id, config.providers[provider])

    store.update_stage(run.run_id, "extract", "running")
    blocks = read_docx_blocks(input_docx)
    store.write_json(run, "01_extracted/blocks.json", [block.to_dict() for block in blocks], stage="extract")
    store.update_stage(run.run_id, "extract", "done")

    store.update_stage(run.run_id, "detect", "running")
    direction = detect_direction("\n".join(block.text for block in blocks))
    store.write_json(run, "02_detect/direction.json", direction.to_dict(), stage="detect")
    store.update_stage(run.run_id, "detect", "done")

    store.update_stage(run.run_id, "chunk", "running")
    segments = blocks_to_segments(blocks)
    if max_segments is not None:
        segments = segments[:max_segments]
    store.write_json(run, "04_chunks/chunks.json", [segment.to_dict() for segment in segments], stage="chunk")
    store.update_stage(run.run_id, "chunk", "done")

    store.update_stage(run.run_id, "translate_free", "running")
    if hasattr(translator, "translate_free_segments"):
        intermediates = translator.translate_free_segments(segments, direction.direction)
        translations = [
            TranslationResult(i.segment_id, i.text, i.provider, i.model, i.raw_status, i.error)
            for i in intermediates
        ]
    else:
        translations = translator.translate_segments(segments, direction.direction, [])
    store.write_jsonl(run, "05_translate_free/translations.jsonl", [item.to_dict() for item in translations], stage="translate_free")
    store.update_stage(run.run_id, "translate_free", "done")

    store.update_stage(run.run_id, "output", "running")
    delivery_dir = run.path / "07_output" / "delivery"
    delivery_dir.mkdir(parents=True, exist_ok=True)
    delivery_docx = delivery_dir / "free_bilingual.docx"
    write_bilingual_docx(
        delivery_docx,
        blocks,
        segments,
        translations,
        direction.direction,
        template_docx_path=input_docx,
        layout="column",
    )
    shutil.copy2(delivery_docx, output_docx)
    store.record_artifact(run.run_id, "output", "07_output/delivery/free_bilingual.docx", delivery_docx)
    store.update_stage(run.run_id, "output", "done")
    return run

