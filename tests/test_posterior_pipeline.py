"""Integration tests for the posterior translation pipeline."""

import json
import tempfile
import unittest
from pathlib import Path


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
        self.assertTrue((run_path / "07_output" / "bilingual.docx").exists())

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
