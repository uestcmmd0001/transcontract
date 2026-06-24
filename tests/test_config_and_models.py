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


if __name__ == "__main__":
    unittest.main()
