import unittest
from pathlib import Path
import tempfile

from docx import Document


ROOT = Path(__file__).resolve().parents[1]


class DocxReaderTests(unittest.TestCase):
    def test_extracts_paragraphs_from_one_cell_table_sample(self):
        from translator_app.docx_reader import read_docx_blocks

        sample = ROOT / "LZL-主合同 中英.docx"
        blocks = read_docx_blocks(sample)
        texts = [block.text for block in blocks if block.text.strip()]

        self.assertGreater(len(texts), 20)
        self.assertIn("供货合同编号2696-01/06/03/2016", texts[0])
        self.assertTrue(all(block.id for block in blocks))
        self.assertTrue(any("table[0]" in block.position_path for block in blocks))


    def test_detects_wrapper_table_and_true_table_structures(self):
        from translator_app.docx_reader import read_docx_blocks

        sample = ROOT / "LZL-主合同 中英.docx"
        blocks = read_docx_blocks(sample)

        self.assertTrue(any(block.type == "table" for block in blocks))
        self.assertTrue(any(block.type == "paragraph" for block in blocks))
        self.assertTrue(any(block.children for block in blocks if block.type == "table"))

    def test_extracts_left_and_right_cells_from_bilingual_sample(self):
        from translator_app.docx_reader import read_docx_blocks

        sample = ROOT / "LZL-主合同 中英.docx"
        blocks = read_docx_blocks(sample)
        joined = "\n".join(block.text for block in blocks)

        self.assertIn("SUPPLY CONTRACT", joined)
        self.assertIn("供货合同编号", joined)

    def test_preserves_empty_paragraph_slots_inside_wrapper_table(self):
        from translator_app.docx_reader import read_docx_blocks

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wrapper.docx"
            doc = Document()
            table = doc.add_table(rows=1, cols=1)
            cell = table.rows[0].cells[0]
            cell.paragraphs[0].text = "标题"
            cell.add_paragraph("")
            cell.add_paragraph("合同价格", style="Body Text")
            for index in range(18):
                cell.add_paragraph(f"占位{index}")
            doc.save(path)

            blocks = read_docx_blocks(path)
            wrapper = blocks[0]
            paragraphs = wrapper.children[0].children

            self.assertEqual(len(paragraphs), 21)
            self.assertEqual(paragraphs[1].text, "")
            self.assertEqual(paragraphs[1].position_path, "body/table[0]/row[0]/cell[0]/p[1]")
            self.assertEqual(paragraphs[2].style, "Body Text")


if __name__ == "__main__":
    unittest.main()
