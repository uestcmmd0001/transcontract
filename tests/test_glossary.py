import unittest
import tempfile
from pathlib import Path

from openpyxl import Workbook


class GlossaryTests(unittest.TestCase):
    def test_matches_chinese_terms_with_longest_match(self):
        from translator_app.glossary import Glossary
        from translator_app.models import Term

        glossary = Glossary(
            [
                Term(en="belt conveyor", zh="带式输送机"),
                Term(en="air cushion belt conveyor", zh="气垫带式输送机"),
            ]
        )

        hits = glossary.match("气垫带式输送机应满足合同要求。", "zh_to_en", "s1")

        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].source, "气垫带式输送机")
        self.assertEqual(hits[0].target, "air cushion belt conveyor")

    def test_matches_english_terms_with_normalized_spacing_and_word_boundary(self):
        from translator_app.glossary import Glossary
        from translator_app.models import Term

        glossary = Glossary([Term(en="air cushion belt conveyor", zh="气垫带式输送机")])

        hits = glossary.match("The air-cushion belt conveyor is installed.", "en_to_zh", "s1")
        false_hits = glossary.match("The repair-cushion belt conveyor is installed.", "en_to_zh", "s2")

        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].target, "气垫带式输送机")
        self.assertEqual(false_hits, [])

    def test_load_glossary_reads_all_rows_by_default(self):
        from translator_app.glossary import load_glossary

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "terms.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            for index in range(5001):
                sheet.append([f"term {index}", f"术语{index}", ""])
            workbook.save(path)

            glossary = load_glossary(path)

            self.assertEqual(len(glossary.terms), 5001)
            self.assertEqual(glossary.terms[-1].en, "term 5000")

    def test_loaded_terms_and_hits_keep_excel_row_lineage(self):
        from translator_app.glossary import load_glossary

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "terms.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.append(["English", "中文", "category"])
            sheet.append(["contract price", "合同价格", "legal"])
            workbook.save(path)

            glossary = load_glossary(path)
            hits = glossary.match("合同价格应按合同执行。", "zh_to_en", "s1")

            self.assertEqual(glossary.terms[0].row_indices, [2])
            self.assertEqual(hits[0].glossary_rows, [2])

    def test_load_glossary_reads_word_table_terms_with_row_lineage(self):
        from docx import Document
        from translator_app.glossary import load_glossary

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "terms.docx"
            doc = Document()
            table = doc.add_table(rows=3, cols=3)
            table.rows[0].cells[0].text = "English"
            table.rows[0].cells[1].text = "中文"
            table.rows[0].cells[2].text = "Category"
            table.rows[1].cells[0].text = "cooling water"
            table.rows[1].cells[1].text = "冷却水"
            table.rows[1].cells[2].text = "utility"
            table.rows[2].cells[0].text = "swirl tank"
            table.rows[2].cells[1].text = "旋流池"
            table.rows[2].cells[2].text = "equipment"
            doc.save(path)

            glossary = load_glossary(path)
            en_hits = glossary.match("The swirl tank needs cooling water.", "en_to_zh", "s1")
            zh_hits = glossary.match("冷却水进入旋流池。", "zh_to_en", "s2")

            self.assertEqual([term.en for term in glossary.terms], ["cooling water", "swirl tank"])
            self.assertEqual(glossary.terms[0].row_indices, [2])
            self.assertEqual(glossary.terms[1].category, "equipment")
            self.assertEqual([hit.target for hit in en_hits], ["旋流池", "冷却水"])
            self.assertEqual(zh_hits[0].glossary_rows, [2])

    def test_load_glossary_reads_merged_word_cells_without_duplicate_expansion(self):
        from docx import Document
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from translator_app.glossary import load_glossary

        def span_cell(cell, span):
            tc_pr = cell._tc.get_or_add_tcPr()
            grid_span = OxmlElement("w:gridSpan")
            grid_span.set(qn("w:val"), str(span))
            tc_pr.append(grid_span)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "merged_terms.docx"
            doc = Document()
            table = doc.add_table(rows=1, cols=2)
            table.rows[0].cells[0].text = "design"
            table.rows[0].cells[1].text = "设计"
            span_cell(table.rows[0].cells[0], 2)
            span_cell(table.rows[0].cells[1], 2)
            doc.save(path)

            glossary = load_glossary(path)

            self.assertEqual(len(glossary.terms), 1)
            self.assertEqual(glossary.terms[0].en, "design")
            self.assertEqual(glossary.terms[0].zh, "设计")

    def test_load_glossary_rejects_unsupported_file_type(self):
        from translator_app.glossary import load_glossary

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "terms.txt"
            path.write_text("cooling water,冷却水", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "Unsupported glossary file type"):
                load_glossary(path)

    def test_glossary_cache_key_changes_when_file_content_changes(self):
        from translator_app.glossary import glossary_cache_key

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "terms.xlsx"
            workbook = Workbook()
            workbook.active.append(["contract price", "合同价格", ""])
            workbook.save(path)

            first_key = glossary_cache_key(path)
            workbook.active.append(["delivery date", "交货日期", ""])
            workbook.save(path)
            second_key = glossary_cache_key(path)

            self.assertNotEqual(first_key, second_key)

    def test_glossary_cache_key_is_safe_as_filename(self):
        from translator_app.glossary import glossary_cache_key

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "terms.xlsx"
            workbook = Workbook()
            workbook.active.append(["contract price", "合同价格", ""])
            workbook.save(path)

            key = glossary_cache_key(path)

            self.assertNotRegex(key, r'[<>:"/\\|?*]')

    def test_glossary_writes_and_reuses_cache_file(self):
        from translator_app.glossary import glossary_cache_key, load_glossary

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "terms.xlsx"
            cache_dir = root / "cache"
            workbook = Workbook()
            workbook.active.append(["contract price", "合同价格", ""])
            workbook.save(path)

            first = load_glossary(path, cache_dir=cache_dir)
            cache_file = cache_dir / "glossary" / f"{glossary_cache_key(path)}.json"
            cached_text = cache_file.read_text(encoding="utf-8")
            second = load_glossary(path, cache_dir=cache_dir)

            self.assertEqual(len(first.terms), 1)
            self.assertEqual(len(second.terms), 1)
            self.assertTrue(cache_file.exists())
            self.assertEqual(cache_file.read_text(encoding="utf-8"), cached_text)
            self.assertEqual(second.terms[0].row_indices, [1])

    def test_glossary_uses_indexed_matchers(self):
        from translator_app.glossary import Glossary
        from translator_app.models import Term

        glossary = Glossary(
            [
                Term(en="belt conveyor", zh="带式输送机"),
                Term(en="air cushion belt conveyor", zh="气垫带式输送机"),
            ]
        )

        zh_hits = glossary.match("气垫带式输送机应满足合同要求。", "zh_to_en", "s1")
        en_hits = glossary.match("The air-cushion belt conveyor is installed.", "en_to_zh", "s2")

        self.assertEqual(glossary.matcher_name, "trie")
        self.assertEqual(zh_hits[0].source, "气垫带式输送机")
        self.assertEqual(en_hits[0].target, "气垫带式输送机")


    def test_chinese_single_character_terms_are_filtered_from_matching(self):
        from translator_app.glossary import Glossary
        from translator_app.models import Term

        glossary = Glossary([
            Term(en="gold", zh="金"),
            Term(en="supply", zh="供应"),
            Term(en="belt conveyor", zh="带式输送机"),
        ])

        hits = glossary.match("供货合同应包含带式输送机。", "zh_to_en", "s1")

        self.assertEqual([hit.source for hit in hits], ["带式输送机"])

    def test_match_with_audit_reports_filtered_single_character_terms_with_lineage(self):
        from translator_app.glossary import Glossary
        from translator_app.models import Term

        glossary = Glossary([
            Term(en="gold", zh="金", row_indices=[2]),
            Term(en="belt conveyor", zh="带式输送机", row_indices=[3]),
        ])

        result = glossary.match_with_audit("金属带式输送机。", "zh_to_en", "s1")

        self.assertEqual([hit.source for hit in result.accepted], ["带式输送机"])
        self.assertEqual(result.filtered[0].source, "金")
        self.assertEqual(result.filtered[0].filter_reason, "zh_single_character")
        self.assertEqual(result.filtered[0].glossary_rows, [2])

    def test_low_quality_report_detects_duplicates_conflicts_and_english_friction(self):
        from translator_app.glossary import Glossary
        from translator_app.models import Term

        glossary = Glossary(
            [
                Term(en="contract price", zh="合同价格"),
                Term(en="contract price", zh="合同价格"),
                Term(en="air cushion belt conveyor", zh="气垫带式输送机"),
                Term(en="air cushion belt conveyor", zh="空气垫带式输送机"),
                Term(en="repair cushion belt conveyor operator handbook", zh="维修垫操作手册"),
            ]
        )

        report = glossary.low_quality_report()

        self.assertGreaterEqual(report["duplicate_pairs"], 1)
        self.assertGreaterEqual(report["conflicts"], 1)
        self.assertTrue(report["english_friction"])


if __name__ == "__main__":
    unittest.main()
