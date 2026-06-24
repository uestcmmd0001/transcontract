import unittest


class ChunkerTests(unittest.TestCase):
    def test_builds_segments_from_non_empty_blocks_with_traceable_ids(self):
        from translator_app.chunker import blocks_to_segments
        from translator_app.models import Block

        blocks = [
            Block(id="b1", type="paragraph", text="合同价格", position_path="body/p[0]"),
            Block(id="b2", type="paragraph", text="   ", position_path="body/p[1]"),
            Block(id="b3", type="paragraph", text="交货日期", position_path="body/p[2]"),
        ]

        segments = blocks_to_segments(blocks)

        self.assertEqual([segment.id for segment in segments], ["s00001", "s00002"])
        self.assertEqual([segment.block_id for segment in segments], ["b1", "b3"])
        self.assertEqual(segments[0].text, "合同价格")

    def test_builds_segments_from_true_table_cells_without_flattening_table(self):
        from translator_app.chunker import blocks_to_segments
        from translator_app.models import Block

        blocks = [
            Block(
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
        ]

        segments = blocks_to_segments(blocks)

        self.assertEqual([segment.text for segment in segments], ["合同价格", "交货日期"])
        self.assertEqual([segment.position_path for segment in segments], [
            "body/table[0]/row[0]/cell[0]/p[0]",
            "body/table[0]/row[0]/cell[1]/p[0]",
        ])

    def test_skips_non_chinese_english_paragraphs_so_third_language_is_preserved(self):
        from translator_app.chunker import blocks_to_segments
        from translator_app.models import Block

        blocks = [
            Block(id="b1", type="paragraph", text="合同价格", position_path="body/p[0]"),
            Block(id="b2", type="paragraph", text="Согласно договору", position_path="body/p[1]"),
            Block(id="b3", type="paragraph", text="Delivery Date", position_path="body/p[2]"),
        ]

        segments = blocks_to_segments(blocks)

        self.assertEqual([segment.text for segment in segments], ["合同价格", "Delivery Date"])


if __name__ == "__main__":
    unittest.main()
