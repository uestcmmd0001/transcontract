import importlib.util
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ProjectSkeletonTests(unittest.TestCase):
    def test_translator_app_package_and_cli_exist(self):
        self.assertIsNotNone(importlib.util.find_spec("translator_app"))
        self.assertTrue((ROOT / "cli.py").exists())

    def test_env_example_declares_three_providers_without_real_keys(self):
        env_path = ROOT / ".env.example"
        self.assertTrue(env_path.exists())
        text = env_path.read_text(encoding="utf-8")
        self.assertIn("LLM_DEFAULT_PROVIDER=qwen", text)
        self.assertIn("OPENAI_BASE_URL=https://ai.lt4net.org/v1", text)
        self.assertIn("CLAUDECODE_BASE_URL=https://ai.lt4net.org/", text)
        self.assertIn("QWEN_BASE_URL=http://192.168.48.114:4000/v1/chat/completions", text)
        self.assertIn("QWEN_MODEL=Qwen3-80B", text)
        self.assertNotRegex(text, r"sk-[A-Za-z0-9]{10,}")


if __name__ == "__main__":
    unittest.main()
