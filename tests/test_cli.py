import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class CliTests(unittest.TestCase):
    def test_cli_help_is_available_without_api_key(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "cli.py"), "--help"],
            cwd=str(ROOT),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        self.assertEqual(result.returncode, 0)
        self.assertIn("--provider", result.stdout)

    def test_cli_runs_with_mock_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.docx"
            env = os.environ.copy()
            env["CACHE_DIR"] = str(Path(tmp) / "cache")
            result = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "cli.py"),
                    "--input",
                    str(ROOT / "LZL-主合同 中英.docx"),
                    "--glossary",
                    str(ROOT / "炼铁与储运专业词汇_整理版.xlsx"),
                    "--output",
                    str(output),
                    "--provider",
                    "mock",
                    "--runs-dir",
                    str(Path(tmp) / "runs"),
                ],
                cwd=str(ROOT),
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(output.exists())
            self.assertIn("run_id=", result.stdout)

    def test_cli_parser_accepts_provider_and_protocol_override(self):
        from cli import build_parser

        args = build_parser().parse_args(
            [
                "--input",
                "source.docx",
                "--glossary",
                "terms.xlsx",
                "--output",
                "out.docx",
                "--provider",
                "qwen",
                "--protocol",
                "openai_compatible",
                "--layout",
                "aligned-table",
            ]
        )

        self.assertEqual(args.provider, "qwen")
        self.assertEqual(args.protocol, "openai_compatible")
        self.assertEqual(args.layout, "aligned-table")

    def test_cli_parser_accepts_mixed_bilingual_layout_for_poc_demo(self):
        from cli import build_parser

        args = build_parser().parse_args(
            [
                "--input",
                "source.docx",
                "--glossary",
                "terms.xlsx",
                "--output",
                "out.docx",
                "--provider",
                "qwen",
                "--layout",
                "mixed-bilingual",
            ]
        )

        self.assertEqual(args.layout, "mixed-bilingual")


if __name__ == "__main__":
    unittest.main()
