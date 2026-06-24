import tempfile
import unittest
from pathlib import Path


class ArtifactTests(unittest.TestCase):
    def test_run_manifest_records_stage_and_provider_without_api_key(self):
        from translator_app.artifacts import ArtifactStore
        from translator_app.config import ProviderConfig

        with tempfile.TemporaryDirectory() as tmp:
            store = ArtifactStore(Path(tmp))
            run = store.create_run("source.docx")
            provider = ProviderConfig(
                name="qwen",
                base_url="http://192.168.48.114:4000/v1/chat/completions",
                api_key="sk-secret-value",
                model="Qwen3.5-397B-A17B",
                protocol="openai_compatible",
            )

            store.update_stage(run.run_id, "extract", "done")
            store.record_provider(run.run_id, provider)
            manifest = store.read_manifest(run.run_id)

            self.assertEqual(manifest["stages"]["extract"]["status"], "done")
            self.assertEqual(manifest["provider"]["name"], "qwen")
            self.assertEqual(manifest["provider"]["base_url_host"], "192.168.48.114:4000")
            self.assertNotIn("api_key", str(manifest))
            self.assertNotIn("sk-secret-value", str(manifest))

    def test_provider_safe_dict_records_protocol_but_not_key(self):
        from translator_app.config import ProviderConfig

        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="sk-secret-value",
            model="Qwen3.5-397B-A17B",
            protocol="openai_compatible",
        )

        safe = provider.to_safe_dict()

        self.assertEqual(safe["protocol"], "openai_compatible")
        self.assertNotIn("sk-secret-value", str(safe))

    def test_store_finds_existing_run_path(self):
        from translator_app.artifacts import ArtifactStore

        with tempfile.TemporaryDirectory() as tmp:
            store = ArtifactStore(Path(tmp))
            run = store.create_run("source.docx")

            found = store.get_run(run.run_id)

            self.assertEqual(found.run_id, run.run_id)
            self.assertEqual(found.path, run.path)

    def test_store_records_artifact_path_and_hash_when_writing_json(self):
        from translator_app.artifacts import ArtifactStore

        with tempfile.TemporaryDirectory() as tmp:
            store = ArtifactStore(Path(tmp))
            run = store.create_run("source.docx")

            store.write_json(run, "01_extracted/blocks.json", [{"id": "b1"}], stage="extract")
            manifest = store.read_manifest(run.run_id)

            artifact = manifest["stages"]["extract"]["artifacts"][0]
            self.assertEqual(artifact["path"], "01_extracted/blocks.json")
            self.assertRegex(artifact["sha256"], r"^[a-f0-9]{64}$")
            self.assertIn("updated_at", manifest["stages"]["extract"])

    def test_manifest_records_stage_lifecycle_timestamps(self):
        from translator_app.artifacts import ArtifactStore

        with tempfile.TemporaryDirectory() as tmp:
            store = ArtifactStore(Path(tmp))
            run = store.create_run("source.docx")
            store.update_stage(run.run_id, "extract", "running")
            store.update_stage(run.run_id, "extract", "done")
            manifest = store.read_manifest(run.run_id)

            self.assertIn("started_at", manifest)
            self.assertIn("ended_at", manifest["stages"]["extract"])
            self.assertIn("duration", manifest["stages"]["extract"])


if __name__ == "__main__":
    unittest.main()
