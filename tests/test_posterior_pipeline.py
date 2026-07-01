"""Integration tests for the posterior translation pipeline."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch


def _make_minimal_docx(path: Path) -> None:
    """Create a minimal .docx file for testing."""
    from docx import Document
    doc = Document()
    doc.add_paragraph("The swirl tank requires regular maintenance.")
    doc.add_paragraph("The blast furnace operates at high temperature.")
    doc.add_paragraph("Contract price shall be paid in full.")
    doc.save(str(path))


def _make_minimal_glossary(path: Path) -> None:
    """Create a minimal .xlsx glossary for testing."""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["English", "Chinese", "Category"])
    ws.append(["swirl tank", "旋流池", "equipment"])
    ws.append(["blast furnace", "鼓风炉", "equipment"])
    wb.save(str(path))


def _make_minimal_word_glossary(path: Path) -> None:
    """Create a minimal .docx glossary table for testing."""
    from docx import Document
    document = Document()
    table = document.add_table(rows=3, cols=3)
    table.rows[0].cells[0].text = "English"
    table.rows[0].cells[1].text = "Chinese"
    table.rows[0].cells[2].text = "Category"
    table.rows[1].cells[0].text = "swirl tank"
    table.rows[1].cells[1].text = "旋流池"
    table.rows[1].cells[2].text = "equipment"
    table.rows[2].cells[0].text = "blast furnace"
    table.rows[2].cells[1].text = "鼓风炉"
    table.rows[2].cells[2].text = "equipment"
    document.save(str(path))


class PosteriorPipelineTests(unittest.TestCase):

    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp = Path(self.tmp_dir.name)
        self.input_docx = self.tmp / "input.docx"
        self.glossary = self.tmp / "glossary.xlsx"
        self.output_docx = self.tmp / "output.docx"
        _make_minimal_docx(self.input_docx)
        _make_minimal_glossary(self.glossary)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_posterior_pipeline_completes_and_produces_artifacts(self):
        from translator_app.pipeline import run_pipeline

        run = run_pipeline(
            input_docx=self.input_docx,
            glossary_xlsx=self.glossary,
            output_docx=self.output_docx,
            provider="mock",
            runs_dir=str(self.tmp / "runs"),
            term_mode="posterior",
        )

        run_path = run.path
        # Pass 1 中间译文存在
        self.assertTrue((run_path / "05_translate_free" / "translations.jsonl").exists())
        # align 产物存在
        self.assertTrue((run_path / "06_align" / "term_corrections.jsonl").exists())
        self.assertTrue((run_path / "06_align" / "align_summary.json").exists())
        # Pass 2 产物存在
        self.assertTrue((run_path / "06_post_rewrite" / "revised_translations.jsonl").exists())
        # 最终双语文档存在
        self.assertTrue((run_path / "07_output" / "delivery" / "bilingual.docx").exists())

    def test_posterior_intermediate_translations_have_term_map_field(self):
        from translator_app.pipeline import run_pipeline

        run = run_pipeline(
            input_docx=self.input_docx,
            glossary_xlsx=self.glossary,
            output_docx=self.output_docx,
            provider="mock",
            runs_dir=str(self.tmp / "runs"),
            term_mode="posterior",
        )

        lines = (run.path / "05_translate_free" / "translations.jsonl").read_text(encoding="utf-8").strip().splitlines()
        self.assertGreater(len(lines), 0)
        for line in lines:
            row = json.loads(line)
            self.assertIn("term_map", row)
            self.assertIsInstance(row["term_map"], dict)

    def test_posterior_align_summary_counts_match_segment_count(self):
        from translator_app.pipeline import run_pipeline

        run = run_pipeline(
            input_docx=self.input_docx,
            glossary_xlsx=self.glossary,
            output_docx=self.output_docx,
            provider="mock",
            runs_dir=str(self.tmp / "runs"),
            term_mode="posterior",
        )

        summary = json.loads((run.path / "06_align" / "align_summary.json").read_text(encoding="utf-8"))
        total = summary["total_segments"]
        self.assertEqual(total, summary["needs_rewrite"] + summary["pass_through"])
        self.assertGreater(total, 0)

    def test_posterior_resume_from_align_reuses_glossary_and_translate_free(self):
        from translator_app.artifacts import ArtifactStore
        from translator_app.pipeline import run_pipeline

        runs_dir = self.tmp / "runs"
        first = run_pipeline(
            input_docx=self.input_docx,
            glossary_xlsx=self.glossary,
            output_docx=self.output_docx,
            provider="mock",
            runs_dir=str(runs_dir),
            term_mode="posterior",
        )
        glossary_path = first.path / "03_glossary" / "term_hits.json"
        pass1_path = first.path / "05_translate_free" / "translations.jsonl"
        glossary_mtime = glossary_path.stat().st_mtime_ns
        pass1_mtime = pass1_path.stat().st_mtime_ns
        time.sleep(0.01)

        second = run_pipeline(
            input_docx=self.input_docx,
            glossary_xlsx=self.glossary,
            output_docx=self.tmp / "output2.docx",
            provider="mock",
            runs_dir=str(runs_dir),
            resume=first.run_id,
            from_stage="align",
            term_mode="posterior",
        )
        manifest = ArtifactStore(runs_dir).read_manifest(first.run_id)

        self.assertEqual(second.run_id, first.run_id)
        self.assertEqual(glossary_path.stat().st_mtime_ns, glossary_mtime)
        self.assertEqual(pass1_path.stat().st_mtime_ns, pass1_mtime)
        self.assertEqual(manifest["stages"]["glossary"]["status"], "reused")
        self.assertEqual(manifest["stages"]["translate_free"]["status"], "reused")
        self.assertEqual(manifest["stages"]["align"]["status"], "done")

    def test_posterior_progress_reports_internal_stages(self):
        from translator_app.pipeline import run_pipeline

        messages = []
        run_pipeline(
            input_docx=self.input_docx,
            glossary_xlsx=self.glossary,
            output_docx=self.output_docx,
            provider="mock",
            runs_dir=str(self.tmp / "runs"),
            term_mode="posterior",
            progress_callback=messages.append,
        )

        joined = "\n".join(messages)
        self.assertIn("自由翻译", joined)
        self.assertIn("对齐术语", joined)
        self.assertIn("润色术语", joined)

    def test_posterior_manifest_records_audit_and_output_artifacts(self):
        from translator_app.artifacts import ArtifactStore
        from translator_app.pipeline import run_pipeline

        runs_dir = self.tmp / "runs"
        run = run_pipeline(
            input_docx=self.input_docx,
            glossary_xlsx=self.glossary,
            output_docx=self.output_docx,
            provider="mock",
            runs_dir=str(runs_dir),
            term_mode="posterior",
        )
        manifest = ArtifactStore(runs_dir).read_manifest(run.run_id)
        audit_paths = {item["path"] for item in manifest["stages"]["audit"]["artifacts"]}
        output_paths = {item["path"] for item in manifest["stages"]["output"]["artifacts"]}

        self.assertIn("07_audit/term_audit.xlsx", audit_paths)
        self.assertIn("07_audit/glossary_highlighted.xlsx", audit_paths)
        self.assertIn("07_output/delivery/bilingual.docx", output_paths)
        self.assertIn("07_output/delivery/bilingual_pass1.docx", output_paths)
        self.assertIn("07_output/delivery/bilingual_pass2_marked.docx", output_paths)

    def test_posterior_output_directory_keeps_only_top_level_report_docs(self):
        from translator_app.pipeline import run_pipeline

        output_dir = self.tmp / "clean_delivery"
        output_dir.mkdir()
        run = run_pipeline(
            input_docx=self.input_docx,
            glossary_xlsx=self.glossary,
            output_docx=output_dir / "input01_posterior_zh.docx",
            provider="mock",
            runs_dir=str(output_dir / "runs"),
            term_mode="posterior",
        )

        top_level_docx = sorted(path.name for path in output_dir.glob("*.docx"))
        delivery_docx = sorted(path.name for path in (run.path / "07_output" / "delivery").glob("*.docx"))
        review_docx = sorted(path.name for path in (run.path / "07_output" / "review").glob("*.docx"))

        self.assertEqual(top_level_docx, ["pass1_bilingual.docx", "pass2_bilingual_marked.docx"])
        self.assertEqual(delivery_docx, ["bilingual.docx", "bilingual_pass1.docx", "bilingual_pass2_marked.docx"])
        self.assertEqual(review_docx, ["bilingual_aligned.docx", "bilingual_aligned_marked.docx"])

    def test_posterior_manifest_records_word_glossary_highlight_artifact(self):
        from translator_app.artifacts import ArtifactStore
        from translator_app.pipeline import run_pipeline

        runs_dir = self.tmp / "runs"
        word_glossary = self.tmp / "glossary.docx"
        _make_minimal_word_glossary(word_glossary)

        run = run_pipeline(
            input_docx=self.input_docx,
            glossary_xlsx=word_glossary,
            output_docx=self.output_docx,
            provider="mock",
            runs_dir=str(runs_dir),
            term_mode="posterior",
        )
        manifest = ArtifactStore(runs_dir).read_manifest(run.run_id)
        audit_paths = {item["path"] for item in manifest["stages"]["audit"]["artifacts"]}

        self.assertTrue((run.path / "07_audit" / "glossary_highlighted.docx").exists())
        self.assertIn("07_audit/glossary_highlighted.docx", audit_paths)
        self.assertNotIn("07_audit/glossary_highlighted.xlsx", audit_paths)

    def test_posterior_records_degraded_capability_when_translator_lacks_free_pass(self):
        from translator_app.artifacts import ArtifactStore
        from translator_app.models import TranslationResult
        from translator_app.pipeline import run_pipeline

        class PriorOnlyTranslator:
            prompt_terms = []

            def translate_segments(self, segments, direction, term_hits):
                return [
                    TranslationResult(segment.id, "涡流池需要维护。", "fake", "prior-only")
                    for segment in segments
                ]

            def rewrite_terms(self, payloads, direction):
                return []

        runs_dir = self.tmp / "runs"
        run = run_pipeline(
            input_docx=self.input_docx,
            glossary_xlsx=self.glossary,
            output_docx=self.output_docx,
            provider="mock",
            runs_dir=str(runs_dir),
            translator_override=PriorOnlyTranslator(),
            term_mode="posterior",
        )
        manifest = ArtifactStore(runs_dir).read_manifest(run.run_id)
        translate_stage = manifest["stages"]["translate_free"]

        self.assertEqual(translate_stage["posterior_capability"], "degraded")
        self.assertIn("translate_free_segments", translate_stage["degraded_reason"])

    def test_posterior_pass2_marked_docx_contains_revised_term_highlight(self):
        from docx import Document
        from docx.enum.text import WD_COLOR_INDEX
        from translator_app.models import IntermediateTranslation, TranslationResult
        from translator_app.pipeline import run_pipeline

        class MissingTermMapTranslator:
            prompt_terms = []

            def translate_free_segments(self, segments, direction):
                return [
                    IntermediateTranslation(
                        segment_id=segment.id,
                        text="涡流池需要维护。" if "swirl tank" in segment.text.lower() else "无术语内容。",
                        provider="fake",
                        model="missing-term-map",
                        term_map={},
                    )
                    for segment in segments
                ]

            def rewrite_terms(self, payloads, direction):
                results = []
                for payload in payloads:
                    text = payload["current_translation"].replace("涡流池", "旋流池")
                    results.append((
                        TranslationResult(payload["id"], text, "fake", "missing-term-map"),
                        [{
                            "source_term": "swirl tank",
                            "decision": "revised",
                            "before": "涡流池",
                            "after": "旋流池",
                            "reason": "apply glossary",
                        }],
                    ))
                return results

        run = run_pipeline(
            input_docx=self.input_docx,
            glossary_xlsx=self.glossary,
            output_docx=self.output_docx,
            provider="mock",
            runs_dir=str(self.tmp / "runs"),
            translator_override=MissingTermMapTranslator(),
            term_mode="posterior",
        )
        marked_docx = run.path / "07_output" / "delivery" / "bilingual_pass2_marked.docx"
        document = Document(str(marked_docx))
        highlighted_text = [
            run.text
            for table in document.tables
            for row in table.rows
            for cell in row.cells
            for paragraph in cell.paragraphs
            for run in paragraph.runs
            if run.font.highlight_color == WD_COLOR_INDEX.YELLOW
        ]

        self.assertIn("swirl tank", "".join(highlighted_text).lower())
        self.assertIn("旋流池", "".join(highlighted_text))

    def test_posterior_stage_failure_is_recorded_in_manifest(self):
        from translator_app.artifacts import ArtifactStore
        from translator_app.pipeline import run_pipeline

        runs_dir = self.tmp / "runs"
        with self.assertRaisesRegex(RuntimeError, "align boom"):
            with patch("translator_app.pipeline.align_all", side_effect=RuntimeError("align boom")):
                run_pipeline(
                    input_docx=self.input_docx,
                    glossary_xlsx=self.glossary,
                    output_docx=self.output_docx,
                    provider="mock",
                    runs_dir=str(runs_dir),
                    term_mode="posterior",
                )

        run_id = next(path.name for path in runs_dir.iterdir() if path.is_dir())
        manifest = ArtifactStore(runs_dir).read_manifest(run_id)
        self.assertEqual(manifest["stages"]["align"]["status"], "failed")

    def test_prior_mode_still_works_as_default(self):
        """Regression: prior mode (default) must not be broken by posterior changes."""
        from translator_app.pipeline import run_pipeline

        run = run_pipeline(
            input_docx=self.input_docx,
            glossary_xlsx=self.glossary,
            output_docx=self.output_docx,
            provider="mock",
            runs_dir=str(self.tmp / "runs"),
            term_mode="prior",
        )

        # Prior mode artifacts
        self.assertTrue((run.path / "05_translate" / "translations.jsonl").exists())
        self.assertTrue((run.path / "07_output" / "bilingual.docx").exists())
        # Posterior-specific dirs should NOT exist in prior mode
        self.assertFalse((run.path / "05_translate_free").exists())


if __name__ == "__main__":
    unittest.main()
