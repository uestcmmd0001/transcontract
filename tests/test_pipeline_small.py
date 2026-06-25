import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document


ROOT = Path(__file__).resolve().parents[1]


class PipelineSmallTests(unittest.TestCase):
    def setUp(self):
        self._cache_tmp = tempfile.TemporaryDirectory()
        self._cache_patch = patch.dict("os.environ", {"CACHE_DIR": self._cache_tmp.name}, clear=False)
        self._cache_patch.start()

    def tearDown(self):
        self._cache_patch.stop()
        self._cache_tmp.cleanup()

    def test_pipeline_with_mock_translator_creates_output_and_trace_artifacts(self):
        from translator_app.pipeline import run_pipeline

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "result.docx"
            run = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=output,
                provider="mock",
                protocol="openai_compatible",
                runs_dir=Path(tmp) / "runs",
            )

            self.assertTrue(output.exists())
            self.assertTrue((run.path / "manifest.json").exists())
            translations_path = run.path / "05_translate" / "translations.jsonl"
            self.assertTrue(translations_path.exists())
            self.assertTrue(translations_path.read_text(encoding="utf-8").splitlines()[0].startswith("{"))
            self.assertTrue((run.path / "06_validate" / "term_report.json").exists())
            doc = Document(str(output))
            self.assertEqual(len(doc.tables[0].rows), 1)
            self.assertEqual(len(doc.tables[0].columns), 2)
            self.assertIn("[mock", doc.tables[0].rows[0].cells[0].text)
            self.assertIn("供货合同编号", doc.tables[0].rows[0].cells[1].text)

    def test_pipeline_accepts_resume_and_from_stage_arguments(self):
        from translator_app.pipeline import run_pipeline

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "result.docx"
            first = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=output,
                provider="mock",
                runs_dir=Path(tmp) / "runs",
            )
            second = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=Path(tmp) / "result2.docx",
                provider="mock",
                runs_dir=Path(tmp) / "runs",
                resume=first.run_id,
                from_stage="translate",
            )

            self.assertEqual(second.run_id, first.run_id)

    def test_from_stage_translate_reuses_previous_stage_artifacts(self):
        from translator_app.artifacts import ArtifactStore
        from translator_app.pipeline import run_pipeline

        with tempfile.TemporaryDirectory() as tmp:
            runs_dir = Path(tmp) / "runs"
            first = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=Path(tmp) / "result.docx",
                provider="mock",
                runs_dir=runs_dir,
                max_segments=3,
            )
            blocks_path = first.path / "01_extracted" / "blocks.json"
            chunks_path = first.path / "04_chunks" / "chunks.json"
            blocks_text = blocks_path.read_text(encoding="utf-8")
            chunks_text = chunks_path.read_text(encoding="utf-8")
            blocks_mtime = blocks_path.stat().st_mtime_ns
            chunks_mtime = chunks_path.stat().st_mtime_ns
            time.sleep(0.01)

            second = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=Path(tmp) / "result2.docx",
                provider="mock",
                runs_dir=runs_dir,
                resume=first.run_id,
                from_stage="translate",
                max_segments=3,
            )
            manifest = ArtifactStore(runs_dir).read_manifest(first.run_id)

            self.assertEqual(second.run_id, first.run_id)
            self.assertEqual(blocks_path.read_text(encoding="utf-8"), blocks_text)
            self.assertEqual(chunks_path.read_text(encoding="utf-8"), chunks_text)
            self.assertEqual(blocks_path.stat().st_mtime_ns, blocks_mtime)
            self.assertEqual(chunks_path.stat().st_mtime_ns, chunks_mtime)
            self.assertEqual(manifest["stages"]["extract"]["status"], "reused")
            self.assertEqual(manifest["stages"]["chunk"]["status"], "reused")

    def test_from_stage_reports_missing_prior_artifact(self):
        from translator_app.pipeline import run_pipeline

        with tempfile.TemporaryDirectory() as tmp:
            runs_dir = Path(tmp) / "runs"
            first = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=Path(tmp) / "result.docx",
                provider="mock",
                runs_dir=runs_dir,
                max_segments=3,
            )
            (first.path / "04_chunks" / "chunks.json").unlink()

            with self.assertRaisesRegex(FileNotFoundError, "Missing required artifact"):
                run_pipeline(
                    input_docx=ROOT / "LZL-主合同 中英.docx",
                    glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                    output_docx=Path(tmp) / "result2.docx",
                    provider="mock",
                    runs_dir=runs_dir,
                    resume=first.run_id,
                    from_stage="translate",
                    max_segments=3,
                )

    def test_resume_without_from_stage_restarts_at_failed_manifest_stage(self):
        from translator_app.artifacts import ArtifactStore
        from translator_app.pipeline import run_pipeline

        with tempfile.TemporaryDirectory() as tmp:
            runs_dir = Path(tmp) / "runs"
            first = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=Path(tmp) / "result.docx",
                provider="mock",
                runs_dir=runs_dir,
                max_segments=3,
            )
            store = ArtifactStore(runs_dir)
            store.update_stage(first.run_id, "translate", "failed")
            blocks_path = first.path / "01_extracted" / "blocks.json"
            blocks_mtime = blocks_path.stat().st_mtime_ns
            time.sleep(0.01)

            second = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=Path(tmp) / "result2.docx",
                provider="mock",
                runs_dir=runs_dir,
                resume=first.run_id,
                max_segments=3,
            )
            manifest = store.read_manifest(first.run_id)

            self.assertEqual(second.run_id, first.run_id)
            self.assertEqual(blocks_path.stat().st_mtime_ns, blocks_mtime)
            self.assertEqual(manifest["stages"]["extract"]["status"], "reused")
            self.assertEqual(manifest["stages"]["translate"]["status"], "done")



    def test_pipeline_records_run_log_entries(self):
        from translator_app.pipeline import run_pipeline

        with tempfile.TemporaryDirectory() as tmp:
            run = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=Path(tmp) / "result.docx",
                provider="mock",
                runs_dir=Path(tmp) / "runs",
                max_segments=1,
            )

            log_text = (run.path / "run.log").read_text(encoding="utf-8")
            self.assertTrue(log_text.strip())
            self.assertIn("extract", log_text)
            self.assertIn("translate", log_text)


    def test_pipeline_writes_term_audit_artifacts(self):
        from openpyxl import load_workbook
        from translator_app.pipeline import run_pipeline

        with tempfile.TemporaryDirectory() as tmp:
            run = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=Path(tmp) / "result.docx",
                provider="mock",
                runs_dir=Path(tmp) / "runs",
                max_segments=3,
            )

            jsonl = run.path / "06_validate" / "term_audit.jsonl"
            xlsx = run.path / "06_validate" / "term_audit.xlsx"
            self.assertTrue(jsonl.exists())
            self.assertTrue(xlsx.exists())
            workbook = load_workbook(xlsx, read_only=True)
            headers = [cell.value for cell in next(workbook.active.iter_rows(max_row=1))]
            self.assertIn("segment_id", headers)
            self.assertIn("in_prompt", headers)
            self.assertIn("final_status", headers)

    def test_pipeline_writes_prompt_terms_and_visual_audit_workbooks(self):
        import json

        from openpyxl import load_workbook
        from translator_app.artifacts import ArtifactStore
        from translator_app.pipeline import run_pipeline

        with tempfile.TemporaryDirectory() as tmp:
            run = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=Path(tmp) / "result.docx",
                provider="mock",
                runs_dir=Path(tmp) / "runs",
                max_segments=3,
            )

            prompt_terms_path = run.path / "05_translate" / "prompt_terms.json"
            audit_xlsx = run.path / "07_audit" / "term_audit.xlsx"
            highlighted_xlsx = run.path / "07_audit" / "glossary_highlighted.xlsx"

            prompt_terms = json.loads(prompt_terms_path.read_text(encoding="utf-8"))
            self.assertTrue(prompt_terms)
            self.assertIn("glossary_rows", prompt_terms[0])
            self.assertTrue(audit_xlsx.exists())
            self.assertTrue(highlighted_xlsx.exists())

            workbook = load_workbook(audit_xlsx, read_only=True)
            headers = [cell.value for cell in next(workbook.active.iter_rows(max_row=1))]
            self.assertIn("glossary_rows", headers)
            self.assertIn("final_status", headers)

            manifest = ArtifactStore(Path(tmp) / "runs").read_manifest(run.run_id)
            self.assertEqual(manifest["stages"]["audit"]["status"], "done")

    def test_pipeline_uses_translator_captured_prompt_terms_not_rebuilt_hits(self):
        import json

        from translator_app.models import TranslationResult
        from translator_app.pipeline import run_pipeline

        class PartialPromptTranslator:
            provider_name = "mock"

            def __init__(self):
                self.prompt_terms = []

            def translate_segments(self, segments, direction, term_hits):
                hits = list(term_hits)
                if hits:
                    hit = hits[0]
                    self.prompt_terms = [
                        {
                            "request_id": "translate-actual",
                            "segment_id": hit.segment_id,
                            "source_term": hit.source,
                            "expected_target": hit.target,
                            "glossary_rows": list(hit.glossary_rows),
                        }
                    ]
                return [
                    TranslationResult(segment_id=segment.id, text="missing terms", provider="mock", model="mock")
                    for segment in segments
                ]

        with tempfile.TemporaryDirectory() as tmp:
            translator = PartialPromptTranslator()
            run = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=Path(tmp) / "result.docx",
                provider="mock",
                runs_dir=Path(tmp) / "runs",
                translator_override=translator,
                max_segments=3,
            )

            prompt_terms = json.loads((run.path / "05_translate" / "prompt_terms.json").read_text(encoding="utf-8"))
            hits = json.loads((run.path / "03_glossary" / "term_hits.json").read_text(encoding="utf-8"))

            self.assertEqual(prompt_terms, translator.prompt_terms)
            self.assertLess(len(prompt_terms), len(hits))

    def test_pipeline_writes_glossary_low_quality_report(self):
        import json

        from translator_app.pipeline import run_pipeline

        with tempfile.TemporaryDirectory() as tmp:
            run = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=Path(tmp) / "result.docx",
                provider="mock",
                runs_dir=Path(tmp) / "runs",
                max_segments=2,
            )

            report_path = run.path / "03_glossary" / "low_quality_terms.json"
            report = json.loads(report_path.read_text(encoding="utf-8"))

            self.assertTrue(report_path.exists())
            self.assertIn("duplicate_pairs", report)
            self.assertIn("conflicts", report)
            self.assertIn("english_friction", report)

    def test_pipeline_uses_global_glossary_cache(self):
        from translator_app.pipeline import run_pipeline

        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "cache"
            with patch.dict("os.environ", {"CACHE_DIR": str(cache_dir)}, clear=False):
                run_pipeline(
                    input_docx=ROOT / "LZL-主合同 中英.docx",
                    glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                    output_docx=Path(tmp) / "result.docx",
                    provider="mock",
                    runs_dir=Path(tmp) / "runs",
                    max_segments=3,
                )

            cache_files = list((cache_dir / "glossary").glob("*.json"))

            self.assertTrue(cache_files)

    def test_from_stage_validate_reuses_existing_translations(self):
        from translator_app.artifacts import ArtifactStore
        from translator_app.pipeline import run_pipeline

        class ShouldNotTranslate:
            def translate_segments(self, segments, direction, term_hits):
                raise AssertionError("translator should not be called before validate")

        with tempfile.TemporaryDirectory() as tmp:
            runs_dir = Path(tmp) / "runs"
            first = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=Path(tmp) / "result.docx",
                provider="mock",
                runs_dir=runs_dir,
                max_segments=3,
            )
            translations_path = first.path / "05_translate" / "translations.jsonl"
            translations_mtime = translations_path.stat().st_mtime_ns
            time.sleep(0.01)

            run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=Path(tmp) / "result2.docx",
                provider="mock",
                runs_dir=runs_dir,
                resume=first.run_id,
                from_stage="validate",
                max_segments=3,
                translator_override=ShouldNotTranslate(),
            )
            manifest = ArtifactStore(runs_dir).read_manifest(first.run_id)

            self.assertEqual(translations_path.stat().st_mtime_ns, translations_mtime)
            self.assertEqual(manifest["stages"]["translate"]["status"], "reused")

    def test_from_stage_output_reuses_validation_report(self):
        from translator_app.artifacts import ArtifactStore
        from translator_app.pipeline import run_pipeline

        class ShouldNotTranslate:
            def translate_segments(self, segments, direction, term_hits):
                raise AssertionError("translator should not be called before output")

        with tempfile.TemporaryDirectory() as tmp:
            runs_dir = Path(tmp) / "runs"
            first = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=Path(tmp) / "result.docx",
                provider="mock",
                runs_dir=runs_dir,
                max_segments=3,
            )
            report_path = first.path / "06_validate" / "term_report.json"
            report_mtime = report_path.stat().st_mtime_ns
            time.sleep(0.01)

            run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=Path(tmp) / "result2.docx",
                provider="mock",
                runs_dir=runs_dir,
                resume=first.run_id,
                from_stage="output",
                max_segments=3,
                translator_override=ShouldNotTranslate(),
            )
            manifest = ArtifactStore(runs_dir).read_manifest(first.run_id)

            self.assertEqual(report_path.stat().st_mtime_ns, report_mtime)
            self.assertEqual(manifest["stages"]["validate"]["status"], "reused")

    def test_pipeline_writes_failed_segments_file(self):
        from translator_app.models import TranslationResult
        from translator_app.pipeline import run_pipeline

        class FailingTranslator:
            provider_name = "mock"

            def translate_segments(self, segments, direction, term_hits):
                return [
                    TranslationResult(
                        segment_id=segment.id,
                        text="",
                        provider="mock",
                        model="mock",
                        raw_status="failed",
                        error="boom",
                    )
                    for segment in segments[:1]
                ]

        with tempfile.TemporaryDirectory() as tmp:
            run = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=Path(tmp) / "result.docx",
                provider="mock",
                runs_dir=Path(tmp) / "runs",
                translator_override=FailingTranslator(),
            )

            failed = run.path / "05_translate" / "failed_segments.json"
            self.assertTrue(failed.exists())
            self.assertIn("boom", failed.read_text(encoding="utf-8"))

    def test_pipeline_runs_term_correction_and_updates_report(self):
        import json

        from translator_app.models import TranslationResult
        from translator_app.pipeline import run_pipeline

        class CorrectingTranslator:
            provider_name = "mock"

            def translate_segments(self, segments, direction, term_hits):
                return [
                    TranslationResult(
                        segment_id=segment.id,
                        text="Supply Contract",
                        provider="mock",
                        model="mock",
                    )
                    for segment in segments
                ]

            def correct_terms(self, translations, missing_terms, direction):
                missing = list(missing_terms)
                first_segment_id = missing[0].segment_id
                target_text = " ".join(hit.target for hit in missing if hit.segment_id == first_segment_id)
                return [
                    TranslationResult(
                        segment_id=first_segment_id,
                        text=target_text,
                        provider="mock",
                        model="mock",
                    )
                ]

        with tempfile.TemporaryDirectory() as tmp:
            run = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=Path(tmp) / "result.docx",
                provider="mock",
                runs_dir=Path(tmp) / "runs",
                translator_override=CorrectingTranslator(),
                max_segments=3,
            )

            report = json.loads((run.path / "06_validate" / "term_report.json").read_text(encoding="utf-8"))

            self.assertEqual(report["correction_count"], 1)
            self.assertEqual(report["correction_failed_count"], 0)
            self.assertGreater(report["total_hits"], 0)

    def test_pipeline_limits_segments_for_smoke_runs(self):
        from translator_app.pipeline import run_pipeline

        with tempfile.TemporaryDirectory() as tmp:
            run = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=Path(tmp) / "limited.docx",
                provider="mock",
                runs_dir=Path(tmp) / "runs",
                max_segments=3,
            )

            chunks = (run.path / "04_chunks" / "chunks.json").read_text(encoding="utf-8")
            self.assertEqual(chunks.count('"id":'), 3)

    def test_pipeline_applies_term_policy_before_prompt_and_validation(self):
        import json

        from openpyxl import Workbook
        from translator_app.models import TranslationResult
        from translator_app.pipeline import run_pipeline

        class CapturingTranslator:
            provider_name = "mock"

            def __init__(self):
                self.prompt_terms = []

            def translate_segments(self, segments, direction, term_hits):
                hits = list(term_hits)
                self.prompt_terms = [
                    {
                        "request_id": "translate-test",
                        "segment_id": hit.segment_id,
                        "source_term": hit.source,
                        "expected_target": hit.target,
                        "glossary_rows": list(hit.glossary_rows),
                        "policy_level": getattr(hit, "policy_level", "hard"),
                    }
                    for hit in hits
                ]
                return [
                    TranslationResult(segment.id, "Contract Price", "mock", "mock")
                    for segment in segments
                ]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            input_docx = root / "input.docx"
            doc = Document()
            doc.add_paragraph("术语 规定 合同价格")
            doc.save(input_docx)
            glossary = root / "glossary.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.append(["English", "中文", "category"])
            sheet.append(["8.26", "术语", "bad"])
            sheet.append(["prescribe, require", "规定", "soft"])
            sheet.append(["Contract Price", "合同价格", "legal"])
            workbook.save(glossary)

            translator = CapturingTranslator()
            run = run_pipeline(
                input_docx=input_docx,
                glossary_xlsx=glossary,
                output_docx=root / "out.docx",
                provider="mock",
                runs_dir=root / "runs",
                translator_override=translator,
            )

            term_hits = json.loads((run.path / "03_glossary" / "term_hits.json").read_text(encoding="utf-8"))
            filtered = json.loads((run.path / "03_glossary" / "filtered_term_hits.json").read_text(encoding="utf-8"))
            prompt_terms = json.loads((run.path / "05_translate" / "prompt_terms.json").read_text(encoding="utf-8"))
            report = json.loads((run.path / "06_validate" / "term_report.json").read_text(encoding="utf-8"))

            self.assertEqual([hit["source"] for hit in term_hits], ["合同价格"])
            self.assertEqual({hit["source"]: hit["filter_reason"] for hit in filtered}, {
                "术语": "target_numeric_or_clause",
            })
            self.assertEqual({item["source_term"]: item["policy_level"] for item in prompt_terms}, {
                "规定": "soft",
                "合同价格": "hard",
            })
            self.assertEqual(report["total_hits"], 1)

    def test_pipeline_writes_structure_report_for_output(self):
        from translator_app.pipeline import run_pipeline

        with tempfile.TemporaryDirectory() as tmp:
            run = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=Path(tmp) / "result.docx",
                provider="mock",
                runs_dir=Path(tmp) / "runs",
                max_segments=3,
            )

            report_path = run.path / "07_output" / "structure_report.json"
            self.assertTrue(report_path.exists())

    def test_pipeline_writes_plain_and_marked_bilingual_outputs(self):
        from translator_app.pipeline import run_pipeline

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "result.docx"
            run = run_pipeline(
                input_docx=ROOT / "LZL-主合同 中英.docx",
                glossary_xlsx=ROOT / "炼铁与储运专业词汇_整理版.xlsx",
                output_docx=output,
                provider="mock",
                runs_dir=root / "runs",
                max_segments=3,
            )

            self.assertTrue(output.exists())
            self.assertTrue((root / "result_marked.docx").exists())
            self.assertTrue((run.path / "07_output" / "bilingual.docx").exists())
            self.assertTrue((run.path / "07_output" / "bilingual_marked.docx").exists())

    def test_marked_output_excludes_filtered_terms_and_marks_soft_terms_differently(self):
        from openpyxl import Workbook
        from translator_app.pipeline import run_pipeline

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            input_docx = root / "input.docx"
            doc = Document()
            table = doc.add_table(rows=1, cols=1)
            cell = table.rows[0].cells[0]
            cell.paragraphs[0].text = "技术文件和合同价格中的单字"
            for index in range(20):
                cell.add_paragraph(f"占位{index}")
            doc.save(input_docx)

            glossary = root / "glossary.xlsx"
            workbook = Workbook()
            workbook.active.append(["English", "中文", "category"])
            workbook.active.append(["file", "文件", ""])
            workbook.active.append(["Contract Price", "合同价格", ""])
            workbook.active.append(["single", "单", ""])
            workbook.save(glossary)

            output = root / "result.docx"
            run_pipeline(
                input_docx=input_docx,
                glossary_xlsx=glossary,
                output_docx=output,
                provider="mock",
                runs_dir=root / "runs",
                max_segments=1,
            )

            result = Document(str(root / "result_marked.docx"))
            runs = result.tables[0].rows[0].cells[1].paragraphs[0].runs
            highlighted = [run.text for run in runs if run.font.highlight_color is not None]
            underlined = [run.text for run in runs if run.font.underline]
            marked = highlighted + underlined
            self.assertEqual(highlighted, ["合同价格"])
            self.assertEqual(underlined, ["文件"])
            self.assertNotIn("单", marked)

    def test_pipeline_uses_input_docx_as_output_template_for_wrapper_styles(self):
        import json

        from openpyxl import Workbook
        from translator_app.models import TranslationResult
        from translator_app.pipeline import run_pipeline

        class OneTranslator:
            provider_name = "mock"
            prompt_terms = []

            def translate_segments(self, segments, direction, term_hits):
                return [TranslationResult(segment.id, "Title", "mock", "mock") for segment in segments]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            input_docx = root / "input.docx"
            doc = Document()
            custom = doc.styles.add_style("ContractTitleStyle", 1)
            custom.font.bold = True
            table = doc.add_table(rows=1, cols=1)
            cell = table.rows[0].cells[0]
            cell.paragraphs[0].text = "标题"
            cell.paragraphs[0].style = "ContractTitleStyle"
            for index in range(20):
                cell.add_paragraph(f"占位{index}")
            doc.save(input_docx)
            glossary = root / "glossary.xlsx"
            workbook = Workbook()
            workbook.active.append(["English", "中文", "category"])
            workbook.active.append(["title", "标题", ""])
            workbook.save(glossary)

            run = run_pipeline(
                input_docx=input_docx,
                glossary_xlsx=glossary,
                output_docx=root / "out.docx",
                provider="mock",
                runs_dir=root / "runs",
                translator_override=OneTranslator(),
                max_segments=1,
            )

            output_doc = Document(str(root / "out.docx"))
            report = json.loads((run.path / "07_output" / "structure_report.json").read_text(encoding="utf-8"))

            self.assertEqual(output_doc.tables[0].rows[0].cells[1].paragraphs[0].style.name, "ContractTitleStyle")
            self.assertEqual(report["wrapper_tables"][0]["lost_styles"], [])

    def test_pipeline_can_write_aligned_table_layout(self):
        from openpyxl import Workbook
        from translator_app.models import TranslationResult
        from translator_app.pipeline import run_pipeline

        class PairTranslator:
            provider_name = "mock"
            prompt_terms = []

            def translate_segments(self, segments, direction, term_hits):
                return [
                    TranslationResult(segment.id, f"EN {index + 1}", "mock", "mock")
                    for index, segment in enumerate(segments)
                ]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            input_docx = root / "input.docx"
            doc = Document()
            table = doc.add_table(rows=1, cols=1)
            cell = table.rows[0].cells[0]
            cell.paragraphs[0].text = "第一段"
            cell.add_paragraph("第二段")
            doc.save(input_docx)
            glossary = root / "glossary.xlsx"
            workbook = Workbook()
            workbook.active.append(["English", "中文", "category"])
            workbook.save(glossary)

            run = run_pipeline(
                input_docx=input_docx,
                glossary_xlsx=glossary,
                output_docx=root / "out.docx",
                provider="mock",
                runs_dir=root / "runs",
                translator_override=PairTranslator(),
                layout="aligned-table",
            )

            output_doc = Document(str(root / "out.docx"))
            marked_doc = Document(str(root / "out_marked.docx"))
            self.assertEqual(len(output_doc.tables[0].rows), 2)
            self.assertEqual(output_doc.tables[0].rows[0].cells[0].text, "EN 1")
            self.assertEqual(output_doc.tables[0].rows[0].cells[1].text, "第一段")
            self.assertEqual(output_doc.tables[0].rows[1].cells[0].text, "EN 2")
            self.assertEqual(output_doc.tables[0].rows[1].cells[1].text, "第二段")
            self.assertEqual(len(marked_doc.tables[0].rows), 2)
            self.assertTrue((run.path / "07_output" / "bilingual_marked.docx").exists())

    def test_pipeline_writes_delivery_and_review_output_variants(self):
        from openpyxl import Workbook
        from translator_app.models import TranslationResult
        from translator_app.pipeline import run_pipeline

        class PairTranslator:
            provider_name = "mock"
            prompt_terms = []

            def translate_segments(self, segments, direction, term_hits):
                return [
                    TranslationResult(segment.id, f"EN {index + 1}", "mock", "mock")
                    for index, segment in enumerate(segments)
                ]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            input_docx = root / "input.docx"
            doc = Document()
            table = doc.add_table(rows=1, cols=1)
            cell = table.rows[0].cells[0]
            cell.paragraphs[0].text = "第一段"
            cell.add_paragraph("第二段")
            for index in range(23):
                cell.add_paragraph(f"占位{index}")
            doc.save(input_docx)
            glossary = root / "glossary.xlsx"
            workbook = Workbook()
            workbook.active.append(["English", "中文", "category"])
            workbook.active.append(["first", "第一", ""])
            workbook.save(glossary)

            run = run_pipeline(
                input_docx=input_docx,
                glossary_xlsx=glossary,
                output_docx=root / "out.docx",
                provider="mock",
                runs_dir=root / "runs",
                translator_override=PairTranslator(),
            )

            output_dir = run.path / "07_output"
            expected = [
                output_dir / "delivery" / "bilingual.docx",
                output_dir / "delivery" / "bilingual_marked.docx",
                output_dir / "review" / "bilingual_aligned.docx",
                output_dir / "review" / "bilingual_aligned_marked.docx",
            ]
            for path in expected:
                self.assertTrue(path.exists(), path)

            delivery_doc = Document(str(output_dir / "delivery" / "bilingual.docx"))
            review_doc = Document(str(output_dir / "review" / "bilingual_aligned.docx"))
            self.assertEqual(len(delivery_doc.tables[0].rows), 1)
            self.assertEqual(len(delivery_doc.tables[0].rows[0].cells), 2)
            self.assertEqual(len(review_doc.tables[0].rows), 25)
            self.assertEqual(review_doc.tables[0].rows[0].cells[0].text, "EN 1")
            self.assertEqual(review_doc.tables[0].rows[0].cells[1].text, "第一段")

    def test_pipeline_reports_compound_term_coverage_gaps(self):
        import json

        from openpyxl import Workbook
        from translator_app.models import TranslationResult
        from translator_app.pipeline import run_pipeline

        class PlainTranslator:
            provider_name = "mock"
            prompt_terms = []

            def translate_segments(self, segments, direction, term_hits):
                return [TranslationResult(segment.id, "range of work", "mock", "mock") for segment in segments]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            input_docx = root / "input.docx"
            doc = Document()
            doc.add_paragraph("工作范围包括设备供应。")
            doc.save(input_docx)
            glossary = root / "glossary.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.append(["English", "中文", "category"])
            sheet.append(["range", "范围", "generic"])
            sheet.append(["equipment", "设备", "generic"])
            workbook.save(glossary)

            run = run_pipeline(
                input_docx=input_docx,
                glossary_xlsx=glossary,
                output_docx=root / "out.docx",
                provider="mock",
                runs_dir=root / "runs",
                translator_override=PlainTranslator(),
            )

            gaps_path = run.path / "03_glossary" / "term_coverage_gaps.json"
            gaps = json.loads(gaps_path.read_text(encoding="utf-8"))

            self.assertTrue(gaps_path.exists())
            self.assertEqual(gaps[0]["phrase"], "工作范围")
            self.assertEqual(gaps[0]["reason"], "compound_phrase_contains_only_soft_generic_term")
            self.assertEqual(gaps[0]["matched_term"], "范围")

    def test_pipeline_mixed_bilingual_translates_each_segment_by_its_own_language(self):
        from openpyxl import Workbook
        from translator_app.models import TranslationResult
        from translator_app.pipeline import run_pipeline

        class RecordingTranslator:
            provider_name = "mock"
            prompt_terms = []

            def __init__(self):
                self.calls = []

            def translate_segments(self, segments, direction, term_hits):
                segment_list = list(segments)
                self.calls.append((direction, [segment.text for segment in segment_list]))
                return [
                    TranslationResult(
                        segment.id,
                        f"中文译文:{segment.text}" if direction == "en_to_zh" else f"English translation:{segment.text}",
                        "mock",
                        "mock",
                    )
                    for segment in segment_list
                ]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            input_docx = root / "input.docx"
            doc = Document()
            doc.add_paragraph("Contract Price")
            doc.add_paragraph("合同价格")
            doc.save(input_docx)
            glossary = root / "glossary.xlsx"
            workbook = Workbook()
            workbook.active.append(["English", "中文", "category"])
            workbook.save(glossary)
            translator = RecordingTranslator()

            run_pipeline(
                input_docx=input_docx,
                glossary_xlsx=glossary,
                output_docx=root / "out.docx",
                provider="mock",
                runs_dir=root / "runs",
                translator_override=translator,
                layout="mixed-bilingual",
            )

            self.assertEqual(
                sorted(translator.calls),
                [("zh_to_en", ["合同价格"])],
            )
            output_doc = Document(str(root / "out.docx"))
            table = output_doc.tables[0]
            # 逐行：行0=英文段(左右都英文原文，不翻译)，行1=中文段(左英译/右中文原文)
            self.assertEqual(table.rows[0].cells[0].text, "Contract Price")
            self.assertEqual(table.rows[0].cells[1].text, "Contract Price")
            self.assertEqual(table.rows[1].cells[0].text, "English translation:合同价格")
            self.assertEqual(table.rows[1].cells[1].text, "合同价格")


if __name__ == "__main__":
    unittest.main()
