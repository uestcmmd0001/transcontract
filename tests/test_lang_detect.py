import unittest


class LanguageDetectionTests(unittest.TestCase):
    def test_detects_chinese_dominant_text_as_zh_to_en(self):
        from translator_app.lang_detect import detect_direction

        result = detect_direction("合同价格指本合同附件中所规定的美元总额。")

        self.assertEqual(result.direction, "zh_to_en")
        self.assertGreater(result.cjk_ratio, 0.5)

    def test_detects_english_dominant_text_as_en_to_zh(self):
        from translator_app.lang_detect import detect_direction

        result = detect_direction("The Contract Price means the total amount in USD defined in Annex A.")

        self.assertEqual(result.direction, "en_to_zh")
        self.assertGreater(result.latin_ratio, 0.5)

    def test_mixed_text_uses_dominant_language(self):
        from translator_app.lang_detect import detect_direction

        result = detect_direction("合同 Contract 价格 Price 应按照本合同条款执行。")

        self.assertEqual(result.direction, "zh_to_en")

    def test_detects_russian_text_as_unsupported_for_translation(self):
        from translator_app.lang_detect import is_translatable_text

        self.assertFalse(is_translatable_text("Согласно договору"))
        self.assertTrue(is_translatable_text("The Contract Price means the total amount."))
        self.assertTrue(is_translatable_text("合同价格指合同总金额。"))


if __name__ == "__main__":
    unittest.main()
