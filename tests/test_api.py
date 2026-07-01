import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class ApiTests(unittest.TestCase):
    def test_run_job_passes_progress_callback_and_term_mode_to_pipeline(self):
        from translator_app import api
        from translator_app.artifacts import RunInfo

        captured = {}

        def fake_pipeline(**kwargs):
            captured.update(kwargs)
            kwargs["progress_callback"]("stage update")
            return RunInfo(run_id="real-run", path=Path("/tmp/real-run"))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            input_path = root / "input.docx"
            glossary_path = root / "glossary.xlsx"
            output_path = root / "out.docx"
            input_path.write_text("doc", encoding="utf-8")
            glossary_path.write_text("glossary", encoding="utf-8")
            with patch.object(api.api_utils, "convert_to_docx", side_effect=lambda path: path), \
                    patch.object(api, "run_pipeline", side_effect=fake_pipeline), \
                    patch.object(api, "RUNS_DIR", root / "runs"):
                api._run_job(
                    "job-test",
                    input_path,
                    glossary_path,
                    output_path,
                    provider="mock",
                    protocol=None,
                    term_mode="posterior",
                )

        job = api._get_job("job-test")
        self.assertEqual(captured["term_mode"], "posterior")
        self.assertTrue(callable(captured["progress_callback"]))
        self.assertEqual(job["status"], "done")
        self.assertEqual(job["progress"], "stage update")
