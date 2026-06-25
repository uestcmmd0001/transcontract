import unittest


class ColumnRolesTests(unittest.TestCase):
    def test_zh_to_en_keeps_english_left_and_source_right(self):
        from translator_app.column_roles import column_roles

        roles = column_roles("zh_to_en")

        self.assertEqual(roles.left_language, "english")
        self.assertEqual(roles.right_language, "chinese")
        self.assertEqual(roles.english_col, "left")
        self.assertEqual(roles.chinese_col, "right")
        self.assertEqual(roles.source_col, "right")
        self.assertEqual(roles.translation_col, "left")
        self.assertEqual(roles.source_language, "chinese")
        self.assertEqual(roles.translation_language, "english")

    def test_en_to_zh_keeps_english_left_and_source_left(self):
        from translator_app.column_roles import column_roles

        roles = column_roles("en_to_zh")

        self.assertEqual(roles.left_language, "english")
        self.assertEqual(roles.right_language, "chinese")
        self.assertEqual(roles.english_col, "left")
        self.assertEqual(roles.chinese_col, "right")
        self.assertEqual(roles.source_col, "left")
        self.assertEqual(roles.translation_col, "right")
        self.assertEqual(roles.source_language, "english")
        self.assertEqual(roles.translation_language, "chinese")

    def test_unknown_direction_is_rejected(self):
        from translator_app.column_roles import column_roles

        with self.assertRaisesRegex(ValueError, "Unknown translation direction"):
            column_roles("fr_to_zh")


if __name__ == "__main__":
    unittest.main()
