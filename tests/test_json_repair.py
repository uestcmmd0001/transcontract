import unittest


class JsonRepairTests(unittest.TestCase):
    def test_parses_json_array_inside_markdown_fence(self):
        from translator_app.json_repair import parse_translation_json

        content = """```json
[
  {"id": "s00001", "translation": "Contract Price"}
]
```"""

        rows = parse_translation_json(content)

        self.assertEqual(rows[0]["id"], "s00001")
        self.assertEqual(rows[0]["translation"], "Contract Price")

    def test_extracts_first_json_array_from_surrounding_text(self):
        from translator_app.json_repair import parse_translation_json

        content = 'Here is the result:\n[{"id":"s1","translation":"Delivery date"}]\nThanks.'

        rows = parse_translation_json(content)

        self.assertEqual(rows, [{"id": "s1", "translation": "Delivery date"}])

    def test_raises_parse_error_for_unrecoverable_content(self):
        from translator_app.json_repair import JsonRepairError, parse_translation_json

        with self.assertRaises(JsonRepairError):
            parse_translation_json("not json at all")

    def test_parses_wrapped_segments_object_from_qwen(self):
        from translator_app.json_repair import parse_translation_json

        content = '{"direction":"zh_to_en","segments":[{"id":"s1","text":"Contract Price"}]}'

        rows = parse_translation_json(content)

        self.assertEqual(rows, [{"id": "s1", "translation": "Contract Price"}])

    def test_prefers_translation_field_in_wrapped_segments_object(self):
        from translator_app.json_repair import parse_translation_json

        content = '{"segments":[{"id":"s1","text":"合同价格","translation":"Contract Price"}]}'

        rows = parse_translation_json(content)

        self.assertEqual(rows, [{"id": "s1", "translation": "Contract Price"}])

    def test_parses_pretty_wrapped_object_with_segments_array(self):
        from translator_app.json_repair import parse_translation_json

        content = """{
  "direction": "zh_to_en",
  "terms": [],
  "segments": [
    {
      "id": "s00001",
      "translation": "Supply Contract No. 2696-01/06/03/2016"
    }
  ]
}"""

        rows = parse_translation_json(content)

        self.assertEqual(rows, [{"id": "s00001", "translation": "Supply Contract No. 2696-01/06/03/2016"}])


if __name__ == "__main__":
    unittest.main()
