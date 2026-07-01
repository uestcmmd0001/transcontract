import json
import tempfile
import unittest
import zipfile
from pathlib import Path


def _make_english_contract(path: Path) -> None:
    from docx import Document

    document = Document()
    document.add_paragraph("The swirl tank requires regular maintenance.")
    table = document.add_table(rows=1, cols=1)
    table.rows[0].cells[0].text = "The blast furnace operates continuously."
    document.save(str(path))


def _make_chinese_contract(path: Path) -> None:
    from docx import Document

    document = Document()
    document.add_paragraph("旋流池需要定期维护。")
    table = document.add_table(rows=1, cols=1)
    table.rows[0].cells[0].text = "鼓风炉连续运行。"
    document.save(str(path))


def _make_word_glossary(path: Path) -> None:
    from docx import Document

    document = Document()
    table = document.add_table(rows=3, cols=2)
    table.rows[0].cells[0].text = "English"
    table.rows[0].cells[1].text = "Chinese"
    table.rows[1].cells[0].text = "swirl tank"
    table.rows[1].cells[1].text = "旋流池"
    table.rows[2].cells[0].text = "blast furnace"
    table.rows[2].cells[1].text = "鼓风炉"
    document.save(str(path))


class DemoTranslator:
    provider_name = "demo-fake"
    prompt_terms = []

    def translate_segments(self, segments, direction, term_hits):
        from translator_app.models import TranslationResult

        self.prompt_terms = [
            {
                "segment_id": hit.segment_id,
                "source_term": hit.source,
                "expected_target": hit.target,
                "glossary_rows": list(hit.glossary_rows),
            }
            for hit in term_hits
        ]
        return [
            TranslationResult(segment.id, self._term_aware_text(segment.text, direction), "fake", "demo")
            for segment in segments
        ]

    def translate_free_segments(self, segments, direction):
        from translator_app.models import IntermediateTranslation

        return [
            IntermediateTranslation(
                segment.id,
                self._free_text(segment.text, direction),
                "fake",
                "demo",
                term_map={},
            )
            for segment in segments
        ]

    def rewrite_terms(self, payloads, direction):
        from translator_app.models import TranslationResult

        results = []
        for payload in payloads:
            text = payload["current_translation"]
            actions = []
            for correction in payload.get("term_corrections", []):
                required = correction["required_term"]
                source = correction["source_term"]
                before = "涡流池" if direction == "en_to_zh" else "vortex tank"
                if before in text:
                    text = text.replace(before, required, 1)
                    decision = "revised"
                else:
                    before = required
                    decision = "already_ok"
                actions.append(
                    {
                        "source_term": source,
                        "decision": decision,
                        "before": before,
                        "after": required,
                        "reason": "demo rewrite",
                    }
                )
            results.append((TranslationResult(payload["id"], text, "fake", "demo"), actions))
        return results

    def correct_terms(self, translations, missing_terms, direction):
        return list(translations)

    def _term_aware_text(self, text: str, direction: str) -> str:
        if direction == "en_to_zh":
            if "swirl tank" in text.lower():
                return "旋流池需要定期维护。"
            if "blast furnace" in text.lower():
                return "鼓风炉连续运行。"
            return "中文译文。"
        if "旋流池" in text:
            return "The swirl tank requires regular maintenance."
        if "鼓风炉" in text:
            return "The blast furnace operates continuously."
        return "English translation."

    def _free_text(self, text: str, direction: str) -> str:
        if direction == "en_to_zh":
            if "swirl tank" in text.lower():
                return "涡流池需要定期维护。"
            if "blast furnace" in text.lower():
                return "高炉连续运行。"
            return "自由译文。"
        if "旋流池" in text:
            return "The vortex tank requires regular maintenance."
        if "鼓风炉" in text:
            return "The furnace operates continuously."
        return "Free translation."


class DemoPipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp = Path(self.tmp_dir.name)
        self.glossary = self.tmp / "word_glossary.docx"
        _make_word_glossary(self.glossary)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_english_demo_pipeline_produces_prior_posterior_and_free_outputs(self):
        from docx import Document
        from docx.enum.text import WD_COLOR_INDEX
        from translator_app.demo_pipeline import run_demo_pipeline

        input_docx = self.tmp / "english.docx"
        output_dir = self.tmp / "demo_en"
        _make_english_contract(input_docx)

        result = run_demo_pipeline(
            input_docx=input_docx,
            glossary_path=self.glossary,
            output_dir=output_dir,
            provider="mock",
            runs_dir=output_dir / "internal",
            translator_override=DemoTranslator(),
        )

        self.assertEqual(result.direction, "en_to_zh")
        self.assertTrue((output_dir / "prior_bilingual_marked.docx").exists())
        self.assertTrue((output_dir / "posterior_bilingual_marked.docx").exists())
        self.assertTrue((output_dir / "free_bilingual.docx").exists())
        self.assertEqual(
            sorted(path.name for path in output_dir.glob("*.docx")),
            ["free_bilingual.docx", "posterior_bilingual_marked.docx", "prior_bilingual_marked.docx"],
        )
        manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["direction"], "en_to_zh")
        self.assertEqual(set(manifest["outputs"]), {"prior", "posterior", "free"})

        prior_doc = Document(str(output_dir / "prior_bilingual_marked.docx"))
        highlighted = "".join(
            run.text
            for table in prior_doc.tables
            for row in table.rows
            for cell in row.cells
            for paragraph in cell.paragraphs
            for run in paragraph.runs
            if run.font.highlight_color == WD_COLOR_INDEX.YELLOW
        )
        self.assertIn("swirl tank", highlighted.lower())
        self.assertIn("旋流池", highlighted)
        self.assertIn("词表行: 2", _docx_xml(output_dir / "prior_bilingual_marked.docx"))
        self.assertIn("词表行: 2", _docx_xml(output_dir / "posterior_bilingual_marked.docx"))

    def test_chinese_demo_pipeline_keeps_left_english_right_chinese_and_table_chinese_over_english(self):
        from docx import Document
        from translator_app.demo_pipeline import run_demo_pipeline

        input_docx = self.tmp / "chinese.docx"
        output_dir = self.tmp / "demo_zh"
        _make_chinese_contract(input_docx)

        result = run_demo_pipeline(
            input_docx=input_docx,
            glossary_path=self.glossary,
            output_dir=output_dir,
            provider="mock",
            runs_dir=output_dir / "internal",
            translator_override=DemoTranslator(),
        )

        self.assertEqual(result.direction, "zh_to_en")
        doc = Document(str(output_dir / "prior_bilingual_marked.docx"))
        body_row = doc.tables[0].rows[0]
        self.assertIn("swirl tank", body_row.cells[0].text.lower())
        self.assertIn("旋流池", body_row.cells[1].text)
        true_table_cell = doc.tables[1].rows[0].cells[0]
        self.assertEqual(true_table_cell.paragraphs[0].text, "鼓风炉连续运行。")
        self.assertEqual(true_table_cell.paragraphs[1].text, "The blast furnace operates continuously.")


def _docx_xml(path: Path) -> str:
    with zipfile.ZipFile(path) as package:
        return "\n".join(
            package.read(name).decode("utf-8", errors="ignore")
            for name in package.namelist()
            if name.endswith(".xml")
        )
