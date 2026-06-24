import tempfile
import unittest
from pathlib import Path


class TranslationCacheTests(unittest.TestCase):
    def test_translation_cache_key_changes_when_terms_change(self):
        from translator_app.models import Segment, TermHit
        from translator_app.translation_cache import translation_cache_key

        segment = Segment(id="s1", block_id="b1", text="合同价格")
        first = translation_cache_key(
            segment=segment,
            direction="zh_to_en",
            term_hits=[
                TermHit("s1", "合同价格", "Contract Price", 0, 4, "zh_to_en"),
            ],
            prompt_version="p1",
            model="model-a",
        )
        second = translation_cache_key(
            segment=segment,
            direction="zh_to_en",
            term_hits=[
                TermHit("s1", "合同价格", "Agreement Price", 0, 4, "zh_to_en"),
            ],
            prompt_version="p1",
            model="model-a",
        )

        self.assertNotEqual(first, second)

    def test_translation_cache_round_trips_result(self):
        from translator_app.models import TranslationResult
        from translator_app.translation_cache import TranslationCache

        with tempfile.TemporaryDirectory() as tmp:
            cache = TranslationCache(Path(tmp))
            result = TranslationResult(
                segment_id="s1",
                text="Contract Price",
                provider="qwen",
                model="Qwen3.5-397B-A17B",
            )

            cache.write("key1", result)
            loaded = cache.read("key1", segment_id="s1")

            self.assertEqual(loaded.text, "Contract Price")
            self.assertEqual(loaded.segment_id, "s1")


if __name__ == "__main__":
    unittest.main()
