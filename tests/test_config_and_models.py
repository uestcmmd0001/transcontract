import unittest
from unittest.mock import patch


class ConfigAndModelTests(unittest.TestCase):
    def test_load_config_defaults_to_qwen_and_keeps_api_key_out_of_safe_dict(self):
        from translator_app.config import load_config

        env = {
            "QWEN_API_KEY": "sk-test-secret-value",
            "QWEN_BASE_URL": "http://192.168.48.114:4000/v1/chat/completions",
            "QWEN_MODEL": "Qwen3-80B",
        }

        config = load_config(env=env)

        self.assertEqual(config.default_provider, "qwen")
        qwen = config.providers["qwen"]
        self.assertEqual(qwen.protocol, "openai_compatible")
        self.assertEqual(qwen.model, "Qwen3-80B")
        safe = qwen.to_safe_dict()
        self.assertEqual(safe["base_url_host"], "192.168.48.114:4000")
        self.assertNotIn("api_key", safe)
        self.assertNotIn("sk-test-secret-value", repr(safe))

    def test_block_segment_and_translation_result_are_json_serializable(self):
        from translator_app.models import Block, Segment, TranslationResult

        block = Block(
            id="b1",
            type="paragraph",
            text="合同价格",
            style="Normal",
            position_path="body/p[1]",
        )
        segment = Segment(id="s1", block_id=block.id, text=block.text)
        result = TranslationResult(segment_id=segment.id, text="Contract Price", provider="mock", model="mock")

        self.assertEqual(block.to_dict()["id"], "b1")
        self.assertEqual(segment.to_dict()["block_id"], "b1")
        self.assertEqual(result.to_dict()["text"], "Contract Price")

    def test_load_config_reads_process_environment_when_env_not_supplied(self):
        from translator_app.config import load_config

        with patch.dict("os.environ", {"QWEN_API_KEY": "sk-from-env"}, clear=False):
            config = load_config()

        self.assertEqual(config.providers["qwen"].api_key, "sk-from-env")

    # --- Step 1: 后验模式新数据模型 ---

    def test_intermediate_translation_to_dict_includes_term_map(self):
        from translator_app.models import IntermediateTranslation

        it = IntermediateTranslation(
            segment_id="s1",
            text="旋流池应定期维护。",
            provider="mock",
            model="mock",
            term_map={"swirl tank": "旋流池"},
        )
        d = it.to_dict()

        self.assertEqual(d["segment_id"], "s1")
        self.assertEqual(d["text"], "旋流池应定期维护。")
        self.assertEqual(d["term_map"], {"swirl tank": "旋流池"})
        self.assertEqual(d["raw_status"], "ok")

    def test_intermediate_translation_defaults_to_empty_term_map(self):
        from translator_app.models import IntermediateTranslation

        it = IntermediateTranslation(segment_id="s2", text="foo", provider="mock", model="mock")

        self.assertEqual(it.term_map, {})

    def test_alignment_result_has_rewrite_needed_is_true_when_any_correction_needs_rewrite(self):
        from translator_app.models import AlignmentResult, TermCorrection

        ar = AlignmentResult(
            segment_id="s1",
            corrections=[
                TermCorrection(
                    segment_id="s1",
                    source_term="swirl tank",
                    glossary_target="旋流池",
                    intermediate_rendering="涡流池",
                    policy_level="hard",
                    needs_rewrite=True,
                    glossary_rows=[42],
                ),
                TermCorrection(
                    segment_id="s1",
                    source_term="blast furnace",
                    glossary_target="鼓风炉",
                    intermediate_rendering="鼓风炉",
                    policy_level="hard",
                    needs_rewrite=False,
                    glossary_rows=[10],
                ),
            ],
        )

        self.assertTrue(ar.has_rewrite_needed)

    def test_alignment_result_has_rewrite_needed_is_false_when_all_already_ok(self):
        from translator_app.models import AlignmentResult, TermCorrection

        ar = AlignmentResult(
            segment_id="s1",
            corrections=[
                TermCorrection(
                    segment_id="s1",
                    source_term="blast furnace",
                    glossary_target="鼓风炉",
                    intermediate_rendering="鼓风炉",
                    policy_level="hard",
                    needs_rewrite=False,
                    glossary_rows=[10],
                )
            ],
        )

        self.assertFalse(ar.has_rewrite_needed)

    def test_alignment_result_to_dict_is_json_serializable(self):
        import json
        from translator_app.models import AlignmentResult, TermCorrection

        ar = AlignmentResult(
            segment_id="s1",
            corrections=[
                TermCorrection(
                    segment_id="s1",
                    source_term="swirl tank",
                    glossary_target="旋流池",
                    intermediate_rendering=None,
                    policy_level="soft",
                    needs_rewrite=True,
                )
            ],
        )
        d = ar.to_dict()
        serialized = json.dumps(d, ensure_ascii=False)

        self.assertIn("swirl tank", serialized)
        self.assertIn("旋流池", serialized)


if __name__ == "__main__":
    unittest.main()
