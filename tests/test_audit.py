import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook, load_workbook


class AuditTests(unittest.TestCase):
    def test_collector_builds_occurrence_and_entry_statuses_from_run_evidence(self):
        from translator_app.audit_collector import collect_audit
        from translator_app.models import FilteredTermHit, TermHit, TranslationResult
        from translator_app.term_verifier import TermVerificationReport

        hits = [
            TermHit("s1", "合同价格", "Contract Price", 0, 4, "zh_to_en", glossary_rows=[2]),
            TermHit("s2", "交货日期", "Delivery Date", 0, 4, "zh_to_en", glossary_rows=[3]),
            TermHit("s3", "设备", "equipment", 0, 2, "zh_to_en", glossary_rows=[4]),
            TermHit("s4", "补正术语", "Corrected Term", 0, 4, "zh_to_en", glossary_rows=[5]),
        ]
        prompt_terms = [
            {
                "request_id": "translate-00001",
                "segment_id": "s1",
                "source_term": "合同价格",
                "expected_target": "Contract Price",
                "glossary_rows": [2],
            },
            {
                "request_id": "translate-00002",
                "segment_id": "s3",
                "source_term": "设备",
                "expected_target": "equipment",
                "glossary_rows": [4],
            },
            {
                "request_id": "translate-00003",
                "segment_id": "s4",
                "source_term": "补正术语",
                "expected_target": "Corrected Term",
                "glossary_rows": [5],
            }
        ]
        translations = [
            TranslationResult("s1", "Contract Price", "mock", "mock"),
            TranslationResult("s2", "Some date", "mock", "mock"),
            TranslationResult("s3", "device", "mock", "mock"),
            TranslationResult("s4", "Corrected Term", "mock", "mock"),
        ]
        report = TermVerificationReport(
            total_hits=4,
            missing=[hits[2]],
            missing_before_correction=[hits[2], hits[3]],
        )
        filtered = [
            FilteredTermHit(
                segment_id="s5",
                source="金",
                target="gold",
                start=0,
                end=1,
                direction="zh_to_en",
                glossary_rows=[6],
                filter_reason="zh_single_character",
            )
        ]

        audit = collect_audit(hits, prompt_terms, translations, report, filtered)

        by_source = {row["source_term"]: row for row in audit.occurrences}
        self.assertEqual(by_source["合同价格"]["final_status"], "injected_honored")
        self.assertEqual(by_source["交货日期"]["final_status"], "matched_not_injected")
        self.assertEqual(by_source["设备"]["final_status"], "injected_missing")
        self.assertEqual(by_source["补正术语"]["final_status"], "injected_corrected")
        self.assertEqual(by_source["金"]["final_status"], "matched_filtered")
        self.assertFalse(by_source["交货日期"]["in_prompt"])
        self.assertEqual(audit.entries[2]["status"], "injected_honored")
        self.assertEqual(audit.entries[3]["status"], "matched_not_injected")
        self.assertEqual(audit.entries[4]["status"], "injected_missing")
        self.assertEqual(audit.entries[5]["status"], "injected_corrected")
        self.assertEqual(audit.entries[6]["status"], "matched_filtered")

    def test_export_writes_highlighted_glossary_and_focused_audit_workbook(self):
        from translator_app.audit_collector import AuditData
        from translator_app.audit_export import STATUS_COLORS, export_audit_xlsx

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            glossary = root / "glossary.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.append(["English", "中文", "category"])
            sheet.append(["contract price", "合同价格", "legal"])
            sheet.append(["delivery date", "交货日期", "legal"])
            workbook.save(glossary)

            audit = AuditData(
                occurrences=[
                    {
                        "segment_id": "s1",
                        "source_term": "合同价格",
                        "expected_target": "Contract Price",
                        "source_snippet": "合同价格",
                        "glossary_rows": "2",
                        "in_prompt": True,
                        "matched_before_translation": True,
                        "present_after_translation": True,
                        "corrected": False,
                        "final_status": "injected_honored",
                    }
                ],
                entries={
                    2: {
                        "status": "injected_honored",
                        "match_count": 1,
                        "segment_ids": ["s1"],
                    }
                },
            )

            paths = export_audit_xlsx(glossary, root / "07_audit", audit)

            self.assertTrue(paths["term_audit"].exists())
            self.assertTrue(paths["glossary_highlighted"].exists())
            term_book = load_workbook(paths["term_audit"], read_only=True)
            headers = [cell.value for cell in next(term_book.active.iter_rows(max_row=1))]
            self.assertIn("final_status", headers)
            highlighted = load_workbook(paths["glossary_highlighted"])
            self.assertIn("Audit Summary", highlighted.sheetnames)
            self.assertIsNotNone(highlighted.active["A2"].fill.fgColor.rgb)

    def test_export_highlights_filtered_missing_and_not_injected_statuses(self):
        from translator_app.audit_collector import AuditData
        from translator_app.audit_export import STATUS_COLORS, export_audit_xlsx

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            glossary = root / "glossary.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.append(["English", "中文", "category"])
            sheet.append(["gold", "金", "noise"])
            sheet.append(["equipment", "设备", "mach"])
            sheet.append(["delivery date", "交货日期", "legal"])
            sheet.append(["offer", "提供", "generic"])
            workbook.save(glossary)

            audit = AuditData(
                occurrences=[],
                entries={
                    2: {"status": "matched_filtered", "match_count": 1, "segment_ids": ["s1"]},
                    3: {"status": "injected_missing", "match_count": 1, "segment_ids": ["s2"]},
                    4: {"status": "matched_not_injected", "match_count": 1, "segment_ids": ["s3"]},
                    5: {"status": "overridden_by_model", "match_count": 1, "segment_ids": ["s4"]},
                },
            )

            paths = export_audit_xlsx(glossary, root / "07_audit", audit)
            highlighted = load_workbook(paths["glossary_highlighted"])
            sheet = highlighted.active

            self.assertEqual(sheet["A2"].fill.fgColor.rgb[-6:], STATUS_COLORS["matched_filtered"])
            self.assertEqual(sheet["A3"].fill.fgColor.rgb[-6:], STATUS_COLORS["injected_missing"])
            self.assertEqual(sheet["A4"].fill.fgColor.rgb[-6:], STATUS_COLORS["matched_not_injected"])
            self.assertEqual(sheet["A5"].fill.fgColor.rgb[-6:], STATUS_COLORS["overridden_by_model"])

    def test_export_highlights_word_glossary_without_treating_it_as_excel(self):
        from docx import Document
        from translator_app.audit_collector import AuditData
        from translator_app.audit_export import export_audit_xlsx

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            glossary = root / "glossary.docx"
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
            document.save(str(glossary))

            audit = AuditData(
                occurrences=[],
                entries={
                    2: {"status": "revised", "match_count": 1, "segment_ids": ["s1"]},
                },
            )

            paths = export_audit_xlsx(glossary, root / "07_audit", audit)

            self.assertEqual(paths["glossary_highlighted"].suffix, ".docx")
            self.assertTrue(paths["glossary_highlighted"].exists())
            highlighted = Document(str(paths["glossary_highlighted"]))
            self.assertGreaterEqual(len(highlighted.tables), 2)
            self.assertEqual(highlighted.tables[-1].cell(0, 0).text, "status")

    def test_collector_uses_policy_quality_for_low_quality_misused_and_soft_terms(self):
        from translator_app.audit_collector import collect_audit
        from translator_app.models import FilteredTermHit, TermHit, TranslationResult
        from translator_app.term_verifier import TermVerificationReport

        hits = [
            TermHit("s1", "术语", "8.26", 0, 2, "zh_to_en", glossary_rows=[10]),
            TermHit("s2", "规定", "prescribe, require", 0, 2, "zh_to_en", glossary_rows=[11]),
            TermHit("s3", "定义", "define, establish", 0, 2, "zh_to_en", glossary_rows=[12]),
        ]
        prompt_terms = [
            {
                "request_id": "translate-00001",
                "segment_id": "s1",
                "source_term": "术语",
                "expected_target": "8.26",
                "glossary_rows": [10],
                "policy_level": "hard",
            },
            {
                "request_id": "translate-00002",
                "segment_id": "s2",
                "source_term": "规定",
                "expected_target": "prescribe, require",
                "glossary_rows": [11],
                "policy_level": "soft",
            },
            {
                "request_id": "translate-00003",
                "segment_id": "s3",
                "source_term": "定义",
                "expected_target": "define, establish",
                "glossary_rows": [12],
                "policy_level": "soft",
            },
        ]
        translations = [
            TranslationResult("s1", "8.26 Definitions", "mock", "mock"),
            TranslationResult("s2", "The terms shall be interpreted as follows.", "mock", "mock"),
            TranslationResult("s3", "define, establish", "mock", "mock"),
        ]
        filtered = [
            FilteredTermHit(
                "s4",
                "供应",
                "feed（mecc.）",
                0,
                2,
                "zh_to_en",
                glossary_rows=[13],
                filter_reason="target_contains_cjk_punctuation",
            )
        ]

        audit = collect_audit(hits, prompt_terms, translations, TermVerificationReport(total_hits=3, missing=[]), filtered)

        by_source = {row["source_term"]: row for row in audit.occurrences}
        self.assertEqual(by_source["术语"]["final_status"], "injected_misused")
        self.assertEqual(by_source["规定"]["final_status"], "soft_not_used")
        self.assertEqual(by_source["定义"]["final_status"], "soft_used")
        self.assertEqual(by_source["供应"]["final_status"], "filtered_low_quality")
        self.assertEqual(by_source["供应"]["filter_reason"], "target_contains_cjk_punctuation")

    def test_collector_marks_hard_term_as_overridden_when_model_uses_better_contract_word(self):
        from translator_app.audit_collector import collect_audit
        from translator_app.models import TermHit, TranslationResult
        from translator_app.term_verifier import TermVerificationReport

        hit = TermHit("s1", "提供", "offer", 0, 2, "zh_to_en", glossary_rows=[20])
        prompt_terms = [
            {
                "request_id": "translate-00001",
                "segment_id": "s1",
                "source_term": "提供",
                "expected_target": "offer",
                "glossary_rows": [20],
                "policy_level": "hard",
            }
        ]
        translations = [
            TranslationResult("s1", "The Seller shall provide the equipment.", "mock", "mock"),
        ]

        audit = collect_audit(
            [hit],
            prompt_terms,
            translations,
            TermVerificationReport(total_hits=1, missing=[hit], missing_before_correction=[hit]),
        )

        row = audit.occurrences[0]
        self.assertEqual(row["final_status"], "overridden_by_model")
        self.assertEqual(row["override_target"], "provide")
        self.assertEqual(audit.entries[20]["status"], "overridden_by_model")

    def test_collect_posterior_audit_uses_revision_action_statuses(self):
        from translator_app.audit_collector import collect_posterior_audit
        from translator_app.models import TermHit, TranslationResult

        hits = [
            TermHit("s1", "swirl tank", "旋流池", 4, 14, "en_to_zh", glossary_rows=[2]),
            TermHit("s2", "blast furnace", "鼓风炉", 4, 17, "en_to_zh", glossary_rows=[3]),
        ]
        translations = [
            TranslationResult("s1", "旋流池需要维护。", "mock", "mock"),
            TranslationResult("s2", "高炉运行。", "mock", "mock", raw_status="failed", error="network error"),
        ]
        actions = [
            {"segment_id": "s1", "source_term": "swirl tank", "decision": "revised", "after": "旋流池"},
            {"segment_id": "s2", "source_term": "blast furnace", "decision": "revision_failed", "reason": "network error"},
        ]

        audit = collect_posterior_audit(hits, actions, translations)
        statuses = {row["source_term"]: row["final_status"] for row in audit.occurrences}

        self.assertEqual(statuses["swirl tank"], "revised")
        self.assertEqual(statuses["blast furnace"], "revision_failed")
        self.assertEqual(audit.entries[2]["status"], "revised")
        self.assertEqual(audit.entries[3]["status"], "revision_failed")
