import tempfile
import unittest
from pathlib import Path

from docx import Document


class DocxWriterTests(unittest.TestCase):
    def test_writes_body_as_per_row_two_column_bilingual_table_for_zh_to_en(self):
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Block, Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.docx"
            blocks = [
                Block(id="b1", type="paragraph", text="合同价格", style="Normal", position_path="body/p[0]"),
                Block(id="b2", type="paragraph", text="交货日期", style="Normal", position_path="body/p[1]"),
            ]
            segments = [
                Segment(id="s1", block_id="b1", text="合同价格", position_path="body/p[0]"),
                Segment(id="s2", block_id="b2", text="交货日期", position_path="body/p[1]"),
            ]
            results = [
                TranslationResult(segment_id="s1", text="Contract Price", provider="mock", model="mock"),
                TranslationResult(segment_id="s2", text="Delivery Date", provider="mock", model="mock"),
            ]

            write_bilingual_docx(output, blocks, segments, results, "zh_to_en")

            doc = Document(str(output))
            self.assertEqual(len(doc.tables), 1)
            table = doc.tables[0]
            # 逐行对齐：每个源段一行，左译文右原文
            self.assertEqual(len(table.rows), 2)
            self.assertEqual(len(table.columns), 2)
            self.assertEqual(table.rows[0].cells[0].text, "Contract Price")
            self.assertEqual(table.rows[0].cells[1].text, "合同价格")
            self.assertEqual(table.rows[1].cells[0].text, "Delivery Date")
            self.assertEqual(table.rows[1].cells[1].text, "交货日期")

    def test_true_table_cells_stack_chinese_above_english_for_zh_to_en(self):
        from docx import Document
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Block, Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.docx"
            para = Block(
                id="p1",
                type="paragraph",
                text="鼓风炉连续运行。",
                position_path="body/table[0]/row[0]/cell[0]/p[0]",
            )
            cell = Block(
                id="c1",
                type="cell",
                text="鼓风炉连续运行。",
                position_path="body/table[0]/row[0]/cell[0]",
                children=[para],
            )
            block = Block(
                id="t1",
                type="table",
                text="鼓风炉连续运行。",
                position_path="body/table[0]",
                children=[cell],
                rows=1,
                cols=1,
            )
            segment = Segment(
                id="s1",
                block_id="p1",
                text="鼓风炉连续运行。",
                position_path="body/table[0]/row[0]/cell[0]/p[0]",
            )
            result = TranslationResult("s1", "The blast furnace operates continuously.", "fake", "fake")

            write_bilingual_docx(output, [block], [segment], [result], "zh_to_en")

            doc = Document(str(output))
            cell = doc.tables[0].rows[0].cells[0]
            self.assertEqual(cell.paragraphs[0].text, "鼓风炉连续运行。")
            self.assertEqual(cell.paragraphs[1].text, "The blast furnace operates continuously.")


    def test_wrapper_table_renders_as_two_column_bilingual_table(self):
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Block, Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.docx"
            cell = Block(
                id="c1",
                type="cell",
                text="甲\n乙\n" + "\n".join(f"占位{i}" for i in range(18)),
                position_path="body/table[0]/row[0]/cell[0]",
                children=[
                    Block(id="p1", type="paragraph", text="甲", position_path="body/table[0]/row[0]/cell[0]/p[0]"),
                    Block(id="p2", type="paragraph", text="乙", position_path="body/table[0]/row[0]/cell[0]/p[1]"),
                ]
                + [
                    Block(
                        id=f"p{index + 3}",
                        type="paragraph",
                        text=f"占位{index}",
                        position_path=f"body/table[0]/row[0]/cell[0]/p[{index + 2}]",
                    )
                    for index in range(18)
                ],
            )
            block = Block(id="b1", type="table", text="甲\n乙", position_path="body/table[0]", children=[cell], rows=1, cols=1)
            segments = [
                Segment(id="s1", block_id="b1", text="甲", position_path="body/table[0]/row[0]/cell[0]/p[0]"),
                Segment(id="s2", block_id="b1", text="乙", position_path="body/table[0]/row[0]/cell[0]/p[1]"),
            ] + [
                Segment(
                    id=f"s{index + 3}",
                    block_id="b1",
                    text=f"占位{index}",
                    position_path=f"body/table[0]/row[0]/cell[0]/p[{index + 2}]",
                )
                for index in range(18)
            ]
            results = [
                TranslationResult(segment_id="s1", text="A", provider="mock", model="mock"),
                TranslationResult(segment_id="s2", text="B", provider="mock", model="mock"),
            ] + [
                TranslationResult(segment_id=f"s{index + 3}", text=f"P{index}", provider="mock", model="mock")
                for index in range(18)
            ]

            write_bilingual_docx(output, [block], segments, results, "zh_to_en")

            from docx import Document
            doc = Document(str(output))
            table = doc.tables[0]
            self.assertEqual(len(table.rows), 1)
            self.assertEqual(len(table.columns), 2)
            self.assertTrue(table.rows[0].cells[0].text.startswith("A\nB\nP0"))
            self.assertTrue(table.rows[0].cells[1].text.startswith("甲\n乙\n占位0"))

    def test_wrapper_table_preserves_third_language_paragraph_without_segment(self):
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Block, Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.docx"
            children = [
                Block(id="p1", type="paragraph", text="甲", position_path="body/table[0]/row[0]/cell[0]/p[0]"),
                Block(id="p2", type="paragraph", text="Согласно договору", position_path="body/table[0]/row[0]/cell[0]/p[1]"),
            ] + [
                Block(
                    id=f"p{index + 3}",
                    type="paragraph",
                    text=f"占位{index}",
                    position_path=f"body/table[0]/row[0]/cell[0]/p[{index + 2}]",
                )
                for index in range(18)
            ]
            cell = Block(
                id="c1",
                type="cell",
                text="\n".join(child.text for child in children),
                position_path="body/table[0]/row[0]/cell[0]",
                children=children,
            )
            block = Block(id="b1", type="table", text=cell.text, position_path="body/table[0]", children=[cell], rows=1, cols=1)
            segments = [
                Segment(id="s1", block_id="b1", text="甲", position_path="body/table[0]/row[0]/cell[0]/p[0]"),
            ]
            results = [
                TranslationResult(segment_id="s1", text="A", provider="mock", model="mock"),
            ]

            write_bilingual_docx(output, [block], segments, results, "zh_to_en")

            doc = Document(str(output))
            table = doc.tables[0]
            self.assertIn("Согласно договору", table.rows[0].cells[0].text)
            self.assertIn("Согласно договору", table.rows[0].cells[1].text)

    def test_true_table_preserves_grid_and_stacks_source_with_translation_in_each_cell(self):
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Block, Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.docx"
            table_block = Block(
                id="b1",
                type="table",
                text="合同价格\n交货日期",
                position_path="body/table[0]",
                rows=1,
                cols=2,
                children=[
                    Block(
                        id="",
                        type="cell",
                        text="合同价格",
                        position_path="body/table[0]/row[0]/cell[0]",
                        children=[
                            Block(
                                id="",
                                type="paragraph",
                                text="合同价格",
                                position_path="body/table[0]/row[0]/cell[0]/p[0]",
                            )
                        ],
                    ),
                    Block(
                        id="",
                        type="cell",
                        text="交货日期",
                        position_path="body/table[0]/row[0]/cell[1]",
                        children=[
                            Block(
                                id="",
                                type="paragraph",
                                text="交货日期",
                                position_path="body/table[0]/row[0]/cell[1]/p[0]",
                            )
                        ],
                    ),
                ],
            )
            segments = [
                Segment(id="s1", block_id="b1", text="合同价格", position_path="body/table[0]/row[0]/cell[0]/p[0]"),
                Segment(id="s2", block_id="b1", text="交货日期", position_path="body/table[0]/row[0]/cell[1]/p[0]"),
            ]
            results = [
                TranslationResult(segment_id="s1", text="Contract Price", provider="mock", model="mock"),
                TranslationResult(segment_id="s2", text="Delivery Date", provider="mock", model="mock"),
            ]

            write_bilingual_docx(output, [table_block], segments, results, "zh_to_en")

            doc = Document(str(output))
            table = doc.tables[0]
            self.assertEqual(len(table.rows), 1)
            self.assertEqual(len(table.columns), 2)
            self.assertEqual(table.rows[0].cells[0].text, "合同价格\nContract Price")
            self.assertEqual(table.rows[0].cells[1].text, "交货日期\nDelivery Date")

    def test_true_table_preserves_third_language_cell_paragraph_without_segment(self):
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Block, Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.docx"
            table_block = Block(
                id="b1",
                type="table",
                text="合同价格\nСогласно договору",
                position_path="body/table[0]",
                rows=1,
                cols=2,
                children=[
                    Block(
                        id="",
                        type="cell",
                        text="合同价格",
                        position_path="body/table[0]/row[0]/cell[0]",
                        children=[
                            Block(
                                id="",
                                type="paragraph",
                                text="合同价格",
                                position_path="body/table[0]/row[0]/cell[0]/p[0]",
                            )
                        ],
                    ),
                    Block(
                        id="",
                        type="cell",
                        text="Согласно договору",
                        position_path="body/table[0]/row[0]/cell[1]",
                        children=[
                            Block(
                                id="",
                                type="paragraph",
                                text="Согласно договору",
                                position_path="body/table[0]/row[0]/cell[1]/p[0]",
                            )
                        ],
                    ),
                ],
            )
            segments = [
                Segment(id="s1", block_id="b1", text="合同价格", position_path="body/table[0]/row[0]/cell[0]/p[0]"),
            ]
            results = [
                TranslationResult(segment_id="s1", text="Contract Price", provider="mock", model="mock"),
            ]

            write_bilingual_docx(output, [table_block], segments, results, "zh_to_en")

            doc = Document(str(output))
            table = doc.tables[0]
            self.assertEqual(table.rows[0].cells[0].text, "合同价格\nContract Price")
            self.assertEqual(table.rows[0].cells[1].text, "Согласно договору")

    def test_true_table_preserves_mixed_translatable_and_third_language_paragraphs_in_same_cell(self):
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Block, Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.docx"
            table_block = Block(
                id="b1",
                type="table",
                text="合同价格\nСогласно договору",
                position_path="body/table[0]",
                rows=1,
                cols=1,
                children=[
                    Block(
                        id="",
                        type="cell",
                        text="合同价格\nСогласно договору",
                        position_path="body/table[0]/row[0]/cell[0]",
                        children=[
                            Block(
                                id="",
                                type="paragraph",
                                text="合同价格",
                                position_path="body/table[0]/row[0]/cell[0]/p[0]",
                            ),
                            Block(
                                id="",
                                type="paragraph",
                                text="Согласно договору",
                                position_path="body/table[0]/row[0]/cell[0]/p[1]",
                            ),
                        ],
                    ),
                ],
            )
            segments = [
                Segment(id="s1", block_id="b1", text="合同价格", position_path="body/table[0]/row[0]/cell[0]/p[0]"),
            ]
            results = [
                TranslationResult(segment_id="s1", text="Contract Price", provider="mock", model="mock"),
            ]

            write_bilingual_docx(output, [table_block], segments, results, "zh_to_en")

            doc = Document(str(output))
            self.assertEqual(doc.tables[0].rows[0].cells[0].text, "合同价格\nContract Price\nСогласно договору")

    def test_third_language_top_level_paragraph_is_preserved_outside_bilingual_table(self):
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Block, Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.docx"
            blocks = [
                Block(id="b1", type="paragraph", text="合同价格", position_path="body/p[0]"),
                Block(id="b2", type="paragraph", text="Согласно договору", position_path="body/p[1]"),
                Block(id="b3", type="paragraph", text="交货日期", position_path="body/p[2]"),
            ]
            segments = [
                Segment(id="s1", block_id="b1", text="合同价格", position_path="body/p[0]"),
                Segment(id="s2", block_id="b3", text="交货日期", position_path="body/p[2]"),
            ]
            results = [
                TranslationResult(segment_id="s1", text="Contract Price", provider="mock", model="mock"),
                TranslationResult(segment_id="s2", text="Delivery Date", provider="mock", model="mock"),
            ]

            write_bilingual_docx(output, blocks, segments, results, "zh_to_en")

            doc = Document(str(output))
            self.assertEqual(len(doc.tables), 2)
            self.assertEqual(doc.tables[0].rows[0].cells[0].text, "Contract Price")
            self.assertEqual(doc.paragraphs[0].text, "Согласно договору")
            self.assertEqual(doc.tables[1].rows[0].cells[0].text, "Delivery Date")

    def test_styles_header_and_sets_column_widths(self):
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Block, Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.docx"
            block = Block(id="b1", type="paragraph", text="合同价格", style="Heading 1")
            segment = Segment(id="s1", block_id="b1", text="合同价格")
            result = TranslationResult(segment_id="s1", text="Contract Price", provider="mock", model="mock")

            write_bilingual_docx(output, [block], [segment], [result], "zh_to_en")

            doc = Document(str(output))
            table = doc.tables[0]
            header_run = table.rows[0].cells[0].paragraphs[0].runs[0]

            self.assertTrue(header_run.bold)
            self.assertGreater(table.columns[0].width, 0)
            self.assertGreater(table.columns[1].width, 0)

    def test_failed_translation_renders_placeholder_text(self):
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Block, Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.docx"
            block = Block(id="b1", type="paragraph", text="合同价格", style="Normal")
            segment = Segment(id="s1", block_id="b1", text="合同价格")
            result = TranslationResult(segment_id="s1", text="", provider="mock", model="mock", raw_status="failed", error="boom")

            write_bilingual_docx(output, [block], [segment], [result], "zh_to_en")

            doc = Document(str(output))
            row = doc.tables[0].rows[0]
            self.assertIn("翻译失败", row.cells[0].text)

    def test_heading_blocks_render_as_bold_larger_text(self):
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Block, Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.docx"
            block = Block(id="b1", type="heading", text="1. 术语及定义", style="Heading 1")
            segment = Segment(id="s1", block_id="b1", text="1. 术语及定义")
            result = TranslationResult(segment_id="s1", text="1. Terms and Definitions", provider="mock", model="mock")

            write_bilingual_docx(output, [block], [segment], [result], "zh_to_en")

            doc = Document(str(output))
            row = doc.tables[0].rows[0]
            run = row.cells[0].paragraphs[0].runs[0]
            self.assertTrue(run.bold)
            self.assertGreater(run.font.size.pt, 10)

    def test_wrapper_writer_preserves_right_cell_paragraph_slots_and_writes_structure_report(self):
        import json

        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Block, Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.docx"
            report_path = Path(tmp) / "structure_report.json"
            children = [
                Block(id="p1", type="paragraph", text="标题", style="Heading 1", position_path="body/table[0]/row[0]/cell[0]/p[0]"),
                Block(id="p2", type="paragraph", text="", style="Normal", position_path="body/table[0]/row[0]/cell[0]/p[1]"),
                Block(id="p3", type="paragraph", text="合同价格", style="Body Text", position_path="body/table[0]/row[0]/cell[0]/p[2]"),
            ] + [
                Block(
                    id=f"p{index + 4}",
                    type="paragraph",
                    text=f"占位{index}",
                    style="Normal",
                    position_path=f"body/table[0]/row[0]/cell[0]/p[{index + 3}]",
                )
                for index in range(18)
            ]
            cell = Block(
                id="c1",
                type="cell",
                text="\n".join(child.text for child in children if child.text),
                position_path="body/table[0]/row[0]/cell[0]",
                children=children,
            )
            block = Block(id="b1", type="table", text=cell.text, position_path="body/table[0]", children=[cell], rows=1, cols=1)
            segments = [
                Segment(id="s1", block_id="b1", text="标题", position_path="body/table[0]/row[0]/cell[0]/p[0]"),
                Segment(id="s2", block_id="b1", text="合同价格", position_path="body/table[0]/row[0]/cell[0]/p[2]"),
            ]
            results = [
                TranslationResult("s1", "Title", "mock", "mock"),
                TranslationResult("s2", "Contract Price\nwith two sentences", "mock", "mock"),
            ]

            write_bilingual_docx(output, [block], segments, results, "zh_to_en", structure_report_path=report_path)

            doc = Document(str(output))
            table = doc.tables[0]
            left = table.rows[0].cells[0]
            right = table.rows[0].cells[1]
            self.assertEqual(len(left.paragraphs), len(children))
            self.assertEqual(len(right.paragraphs), len(children))
            self.assertEqual(right.paragraphs[0].text, "标题")
            self.assertEqual(right.paragraphs[1].text, "")
            self.assertEqual(right.paragraphs[2].style.name, "Body Text")
            self.assertEqual(left.paragraphs[2].text, "Contract Price\nwith two sentences")
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["wrapper_tables"][0]["input_paragraph_count"], len(children))
            self.assertEqual(report["wrapper_tables"][0]["right_paragraph_count"], len(children))
            self.assertEqual(report["wrapper_tables"][0]["left_paragraph_count"], len(children))

    def test_structure_report_lists_lost_styles_when_output_style_differs(self):
        import json

        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Block, Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.docx"
            report_path = Path(tmp) / "structure_report.json"
            children = [
                Block(id="p1", type="paragraph", text="标题", style="Missing Custom Style", position_path="body/table[0]/row[0]/cell[0]/p[0]"),
            ] + [
                Block(
                    id=f"p{index + 2}",
                    type="paragraph",
                    text=f"占位{index}",
                    style="Normal",
                    position_path=f"body/table[0]/row[0]/cell[0]/p[{index + 1}]",
                )
                for index in range(20)
            ]
            cell = Block(
                id="c1",
                type="cell",
                text="\n".join(child.text for child in children if child.text),
                position_path="body/table[0]/row[0]/cell[0]",
                children=children,
            )
            block = Block(id="b1", type="table", text=cell.text, position_path="body/table[0]", children=[cell], rows=1, cols=1)
            segments = [Segment(id="s1", block_id="b1", text="标题", position_path="body/table[0]/row[0]/cell[0]/p[0]")]
            results = [TranslationResult("s1", "Title", "mock", "mock")]

            write_bilingual_docx(output, [block], segments, results, "zh_to_en", structure_report_path=report_path)

            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(
                report["wrapper_tables"][0]["lost_styles"],
                [{"index": 0, "source_style": "Missing Custom Style", "right_style": "Normal"}],
            )

    def test_template_writer_preserves_right_cell_custom_styles_without_loss(self):
        import json

        from translator_app.docx_reader import read_docx_blocks
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = root / "template.docx"
            output = root / "out.docx"
            report_path = root / "structure_report.json"
            source_doc = Document()
            styles = source_doc.styles
            custom = styles.add_style("ContractTitleStyle", 1)
            custom.font.bold = True
            table = source_doc.add_table(rows=1, cols=1)
            cell = table.rows[0].cells[0]
            cell.paragraphs[0].text = "标题"
            cell.paragraphs[0].style = "ContractTitleStyle"
            cell.add_paragraph("")
            cell.add_paragraph("合同价格", style="Body Text")
            for index in range(18):
                cell.add_paragraph(f"占位{index}")
            source_doc.save(template)

            blocks = read_docx_blocks(template)
            segments = [
                Segment("s1", blocks[0].id, "标题", "body/table[0]/row[0]/cell[0]/p[0]"),
                Segment("s2", blocks[0].id, "合同价格", "body/table[0]/row[0]/cell[0]/p[2]"),
            ]
            translations = [
                TranslationResult("s1", "Title", "mock", "mock"),
                TranslationResult("s2", "Contract Price", "mock", "mock"),
            ]

            write_bilingual_docx(
                output,
                blocks,
                segments,
                translations,
                "zh_to_en",
                structure_report_path=report_path,
                template_docx_path=template,
            )

            result = Document(str(output))
            right = result.tables[0].rows[0].cells[1]
            left = result.tables[0].rows[0].cells[0]
            report = json.loads(report_path.read_text(encoding="utf-8"))

            self.assertEqual(right.paragraphs[0].style.name, "ContractTitleStyle")
            self.assertEqual(right.paragraphs[1].text, "")
            self.assertEqual(right.paragraphs[2].style.name, "Body Text")
            self.assertEqual(left.paragraphs[0].style.name, "ContractTitleStyle")
            self.assertEqual(left.paragraphs[0].text, "Title")
            self.assertEqual(report["wrapper_tables"][0]["lost_styles"], [])

    def test_english_translation_runs_use_times_new_rom_font(self):
        from translator_app.docx_reader import read_docx_blocks
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = root / "template.docx"
            output = root / "out.docx"
            doc = Document()
            table = doc.add_table(rows=1, cols=1)
            cell = table.rows[0].cells[0]
            cell.paragraphs[0].text = "合同价格"
            for index in range(20):
                cell.add_paragraph(f"占位{index}")
            doc.save(template)

            blocks = read_docx_blocks(template)
            segments = [Segment("s1", blocks[0].id, "合同价格", "body/table[0]/row[0]/cell[0]/p[0]")]
            translations = [TranslationResult("s1", "Contract Price", "mock", "mock")]

            write_bilingual_docx(output, blocks, segments, translations, "zh_to_en", template_docx_path=template)

            result = Document(str(output))
            run = result.tables[0].rows[0].cells[0].paragraphs[0].runs[0]
            self.assertEqual(run.font.name, "Times New Roman")

    def test_english_source_runs_use_times_new_rom_font_for_en_to_zh(self):
        from translator_app.docx_reader import read_docx_blocks
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = root / "template.docx"
            output = root / "out.docx"
            doc = Document()
            table = doc.add_table(rows=1, cols=1)
            cell = table.rows[0].cells[0]
            cell.paragraphs[0].text = "Contract Price"
            for index in range(20):
                cell.add_paragraph(f"placeholder{index}")
            doc.save(template)

            blocks = read_docx_blocks(template)
            segments = [Segment("s1", blocks[0].id, "Contract Price", "body/table[0]/row[0]/cell[0]/p[0]")]
            translations = [TranslationResult("s1", "合同价格", "mock", "mock")]

            write_bilingual_docx(output, blocks, segments, translations, "en_to_zh", template_docx_path=template)

            result = Document(str(output))
            run = result.tables[0].rows[0].cells[0].paragraphs[0].runs[0]
            self.assertEqual(run.font.name, "Times New Roman")

    def test_template_writer_puts_english_source_left_and_chinese_translation_right_for_en_to_zh(self):
        from translator_app.docx_reader import read_docx_blocks
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Segment, TermHit, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = root / "template.docx"
            output = root / "out.docx"
            doc = Document()
            table = doc.add_table(rows=1, cols=1)
            cell = table.rows[0].cells[0]
            cell.paragraphs[0].text = "Contract Price"
            cell.paragraphs[0].style = "Heading 1"
            cell.add_paragraph("")
            cell.add_paragraph("Delivery Date", style="Body Text")
            for index in range(18):
                cell.add_paragraph(f"placeholder{index}")
            doc.save(template)

            blocks = read_docx_blocks(template)
            segments = [
                Segment("s1", blocks[0].id, "Contract Price", "body/table[0]/row[0]/cell[0]/p[0]"),
                Segment("s2", blocks[0].id, "Delivery Date", "body/table[0]/row[0]/cell[0]/p[2]"),
            ]
            translations = [
                TranslationResult("s1", "合同价格", "mock", "mock"),
                TranslationResult("s2", "交货日期", "mock", "mock"),
            ]
            hits = [TermHit("s1", "Contract Price", "合同价格", 0, 14, "en_to_zh", glossary_rows=[10])]

            write_bilingual_docx(
                output,
                blocks,
                segments,
                translations,
                "en_to_zh",
                template_docx_path=template,
                mark_terms=hits,
            )

            result = Document(str(output))
            row = result.tables[0].rows[0]
            left = row.cells[0]
            right = row.cells[1]
            self.assertEqual(left.paragraphs[0].text, "Contract Price")
            self.assertEqual(right.paragraphs[0].text, "合同价格")
            self.assertEqual(left.paragraphs[1].text, "")
            self.assertEqual(right.paragraphs[1].text, "")
            self.assertEqual(left.paragraphs[2].text, "Delivery Date")
            self.assertEqual(right.paragraphs[2].text, "交货日期")
            self.assertEqual(left.paragraphs[0].style.name, "Heading 1")
            self.assertEqual(right.paragraphs[0].style.name, "Heading 1")
            self.assertTrue(any(run.font.highlight_color is not None for run in left.paragraphs[0].runs))
            self.assertFalse(any(run.font.highlight_color is not None for run in right.paragraphs[0].runs))

    def test_true_table_cells_stack_chinese_above_english_for_en_to_zh(self):
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Block, Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.docx"
            table_block = Block(
                id="b1",
                type="table",
                text="Contract Price",
                position_path="body/table[0]",
                rows=1,
                cols=1,
                children=[
                    Block(
                        id="",
                        type="cell",
                        text="Contract Price",
                        position_path="body/table[0]/row[0]/cell[0]",
                        children=[
                            Block(
                                id="",
                                type="paragraph",
                                text="Contract Price",
                                position_path="body/table[0]/row[0]/cell[0]/p[0]",
                            )
                        ],
                    ),
                ],
            )
            segments = [
                Segment(id="s1", block_id="b1", text="Contract Price", position_path="body/table[0]/row[0]/cell[0]/p[0]"),
            ]
            results = [
                TranslationResult(segment_id="s1", text="合同价格", provider="mock", model="mock"),
            ]

            write_bilingual_docx(output, [table_block], segments, results, "en_to_zh")

            doc = Document(str(output))
            cell = doc.tables[0].rows[0].cells[0]
            self.assertEqual(cell.paragraphs[0].text, "合同价格")
            self.assertEqual(cell.paragraphs[1].text, "Contract Price")

    def test_marked_output_highlights_recalled_terms_in_source_column(self):
        from translator_app.docx_reader import read_docx_blocks
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Segment, TermHit, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = root / "template.docx"
            output = root / "marked.docx"
            doc = Document()
            table = doc.add_table(rows=1, cols=1)
            cell = table.rows[0].cells[0]
            cell.paragraphs[0].text = "合同价格"
            for index in range(20):
                cell.add_paragraph(f"占位{index}")
            doc.save(template)

            blocks = read_docx_blocks(template)
            segments = [Segment("s1", blocks[0].id, "合同价格", "body/table[0]/row[0]/cell[0]/p[0]")]
            translations = [TranslationResult("s1", "Contract Price", "mock", "mock")]
            hits = [TermHit("s1", "合同价格", "Contract Price", 0, 4, "zh_to_en")]

            write_bilingual_docx(
                output,
                blocks,
                segments,
                translations,
                "zh_to_en",
                template_docx_path=template,
                mark_terms=hits,
            )

            result = Document(str(output))
            right_para = result.tables[0].rows[0].cells[1].paragraphs[0]
            highlighted = [run for run in right_para.runs if run.font.highlight_color is not None]
            self.assertEqual([run.text for run in highlighted], ["合同价格"])

    def test_marked_output_distinguishes_hard_soft_and_filtered_terms(self):
        from translator_app.docx_reader import read_docx_blocks
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import FilteredTermHit, Segment, TermHit, TranslationResult
        from translator_app.term_policy import SoftTermHit

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = root / "template.docx"
            output = root / "marked.docx"
            doc = Document()
            table = doc.add_table(rows=1, cols=1)
            cell = table.rows[0].cells[0]
            cell.paragraphs[0].text = "技术文件和合同价格中的单字"
            for index in range(20):
                cell.add_paragraph(f"占位{index}")
            doc.save(template)

            blocks = read_docx_blocks(template)
            segment = Segment("s1", blocks[0].id, "技术文件和合同价格中的单字", "body/table[0]/row[0]/cell[0]/p[0]")
            translations = [TranslationResult("s1", "Technical Documents and Contract Price", "mock", "mock")]
            terms = [
                SoftTermHit("s1", "文件", "file", 2, 4, "zh_to_en", policy_reason="short_source_generic_target"),
                TermHit("s1", "合同价格", "Contract Price", 5, 9, "zh_to_en"),
                FilteredTermHit("s1", "单", "single", 11, 12, "zh_to_en", filter_reason="zh_single_character"),
            ]

            write_bilingual_docx(
                output,
                blocks,
                [segment],
                translations,
                "zh_to_en",
                template_docx_path=template,
                mark_terms=terms,
            )

            result = Document(str(output))
            runs = result.tables[0].rows[0].cells[1].paragraphs[0].runs
            highlighted = [run.text for run in runs if run.font.highlight_color is not None]
            underlined = [run.text for run in runs if run.font.underline]
            marked = highlighted + underlined
            self.assertEqual(highlighted, ["合同价格"])
            self.assertEqual(underlined, ["文件"])
            self.assertNotIn("单", marked)

    def test_marked_output_adds_comments_to_show_adjacent_term_boundaries(self):
        from translator_app.docx_reader import read_docx_blocks
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Segment, TermHit, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = root / "template.docx"
            output = root / "marked.docx"
            doc = Document()
            table = doc.add_table(rows=1, cols=1)
            cell = table.rows[0].cells[0]
            cell.paragraphs[0].text = "有限公司生产工厂"
            for index in range(20):
                cell.add_paragraph(f"占位{index}")
            doc.save(template)

            blocks = read_docx_blocks(template)
            segment = Segment("s1", blocks[0].id, "有限公司生产工厂", "body/table[0]/row[0]/cell[0]/p[0]")
            translations = [TranslationResult("s1", "Limited company production plant", "mock", "mock")]
            terms = [
                TermHit("s1", "公司", "company", 2, 4, "zh_to_en", glossary_rows=[12279]),
                TermHit("s1", "生产工厂", "production plant", 4, 8, "zh_to_en", glossary_rows=[10435]),
            ]

            write_bilingual_docx(
                output,
                blocks,
                [segment],
                translations,
                "zh_to_en",
                template_docx_path=template,
                mark_terms=terms,
            )

            result = Document(str(output))
            right_para = result.tables[0].rows[0].cells[1].paragraphs[0]
            highlighted = [run.text for run in right_para.runs if run.font.highlight_color is not None]
            comments = [comment.text for comment in result.comments]

            self.assertEqual(highlighted, ["公司", "生产工厂"])
            self.assertTrue(any("术语: 公司 -> company" in text and "词表行: 12279" in text for text in comments))
            self.assertTrue(
                any("术语: 生产工厂 -> production plant" in text and "词表行: 10435" in text for text in comments)
            )

    def test_aligned_table_layout_writes_one_row_per_wrapper_paragraph_for_zh_to_en(self):
        from translator_app.docx_reader import read_docx_blocks
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = root / "template.docx"
            output = root / "aligned.docx"
            doc = Document()
            table = doc.add_table(rows=1, cols=1)
            cell = table.rows[0].cells[0]
            cell.paragraphs[0].text = "第一段"
            cell.add_paragraph("")
            cell.add_paragraph("第二段")
            doc.save(template)

            blocks = read_docx_blocks(template)
            segments = [
                Segment("s1", blocks[0].id, "第一段", "body/table[0]/row[0]/cell[0]/p[0]"),
                Segment("s2", blocks[0].id, "第二段", "body/table[0]/row[0]/cell[0]/p[2]"),
            ]
            translations = [
                TranslationResult("s1", "First paragraph", "mock", "mock"),
                TranslationResult("s2", "Second paragraph", "mock", "mock"),
            ]

            write_bilingual_docx(
                output,
                blocks,
                segments,
                translations,
                "zh_to_en",
                template_docx_path=template,
                layout="aligned-table",
            )

            result = Document(str(output))
            table = result.tables[0]
            self.assertEqual(len(table.rows), 3)
            self.assertEqual(len(table.columns), 2)
            self.assertEqual(table.rows[0].cells[0].text, "First paragraph")
            self.assertEqual(table.rows[0].cells[1].text, "第一段")
            self.assertEqual(table.rows[1].cells[0].text, "")
            self.assertEqual(table.rows[1].cells[1].text, "")
            self.assertEqual(table.rows[2].cells[0].text, "Second paragraph")
            self.assertEqual(table.rows[2].cells[1].text, "第二段")

    def test_aligned_table_layout_keeps_english_source_on_left_for_en_to_zh(self):
        from translator_app.docx_reader import read_docx_blocks
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Segment, TermHit, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = root / "template.docx"
            output = root / "aligned.docx"
            doc = Document()
            table = doc.add_table(rows=1, cols=1)
            cell = table.rows[0].cells[0]
            cell.paragraphs[0].text = "Contract Price"
            doc.save(template)

            blocks = read_docx_blocks(template)
            segment = Segment("s1", blocks[0].id, "Contract Price", "body/table[0]/row[0]/cell[0]/p[0]")
            translations = [TranslationResult("s1", "合同价格", "mock", "mock")]
            hits = [TermHit("s1", "Contract Price", "合同价格", 0, 14, "en_to_zh", glossary_rows=[10])]

            write_bilingual_docx(
                output,
                blocks,
                [segment],
                translations,
                "en_to_zh",
                template_docx_path=template,
                mark_terms=hits,
                layout="aligned-table",
            )

            result = Document(str(output))
            row = result.tables[0].rows[0]
            self.assertEqual(row.cells[0].text, "Contract Price")
            self.assertEqual(row.cells[1].text, "合同价格")
            self.assertEqual(row.cells[0].paragraphs[0].runs[0].font.name, "Times New Roman")
            self.assertTrue(any(run.font.highlight_color is not None for run in row.cells[0].paragraphs[0].runs))

    def test_mixed_bilingual_keeps_left_english_and_right_original_per_segment(self):
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Block, Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "mixed.docx"
            blocks = [
                Block("b1", "paragraph", "Contract Price", position_path="body/p[0]"),
                Block("b2", "paragraph", "合同价格", position_path="body/p[1]"),
            ]
            segments = [
                Segment("s1", "b1", "Contract Price", "body/p[0]"),
                Segment("s2", "b2", "合同价格", "body/p[1]"),
            ]
            translations = [
                TranslationResult("s1", "合同价格", "mock", "mock"),
                TranslationResult("s2", "Contract Price", "mock", "mock"),
            ]

            write_bilingual_docx(output, blocks, segments, translations, "mixed", layout="mixed-bilingual")

            result = Document(str(output))
            table = result.tables[0]
            # 逐行对齐：每段一行
            self.assertEqual(len(table.rows), 2)
            # 左栏永远英文：英文段=英文原文，中文段=译成的英文
            self.assertEqual(table.rows[0].cells[0].text, "Contract Price")
            self.assertEqual(table.rows[1].cells[0].text, "Contract Price")
            # 右栏永远是原文：英文段=英文原文(保留)，中文段=中文原文
            self.assertEqual(table.rows[0].cells[1].text, "Contract Price")
            self.assertEqual(table.rows[1].cells[1].text, "合同价格")

    def test_cloned_source_paragraph_drops_section_break_to_avoid_corrupt_docx(self):
        # 源段落带分节符(<w:sectPr>)时，克隆进单元格不能保留它：分节符里的
        # header/footerReference 指向输入文档的关系 ID，输出包没有这些关系，
        # 悬空引用会让 Word 判定文件损坏拒绝打开。
        import zipfile

        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement

        from translator_app.docx_reader import read_docx_blocks
        from translator_app.docx_writer import write_bilingual_docx
        from translator_app.models import Segment, TranslationResult

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = root / "template.docx"
            output = root / "out.docx"

            source_doc = Document()
            para = source_doc.add_paragraph("合同价格")
            pPr = para._p.get_or_add_pPr()
            sect_pr = OxmlElement("w:sectPr")
            footer_ref = OxmlElement("w:footerReference")
            footer_ref.set(qn("w:type"), "default")
            footer_ref.set(qn("r:id"), "rId999")  # 输出包里不存在的悬空引用
            sect_pr.append(footer_ref)
            pPr.append(sect_pr)
            source_doc.save(template)

            blocks = read_docx_blocks(template)
            segments = [Segment("s1", blocks[0].id, "合同价格", "body/p[0]")]
            translations = [TranslationResult("s1", "Contract Price", "mock", "mock")]

            write_bilingual_docx(
                output,
                blocks,
                segments,
                translations,
                "zh_to_en",
                template_docx_path=template,
            )

            # 能被重新打开（python-docx 解析关系，悬空引用会暴露）
            Document(str(output))
            with zipfile.ZipFile(output) as zf:
                document_xml = zf.read("word/document.xml").decode("utf-8")
            self.assertNotIn("footerReference", document_xml)
            self.assertNotIn("rId999", document_xml)
            # 单元格内不得出现分节符（非法 OOXML）
            self.assertEqual(document_xml.count("<w:sectPr"), 1)


if __name__ == "__main__":
    unittest.main()
