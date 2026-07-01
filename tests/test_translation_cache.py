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

    def test_translation_cache_round_trips_intermediate_translation_term_map(self):
        from translator_app.models import IntermediateTranslation
        from translator_app.translation_cache import TranslationCache

        with tempfile.TemporaryDirectory() as tmp:
            cache = TranslationCache(Path(tmp), namespace="pass1")
            result = IntermediateTranslation(
                segment_id="s1",
                text="旋流池需要维护。",
                provider="qwen",
                model="model-a",
                term_map={"swirl tank": "旋流池"},
            )

            cache.write("key1", result)
            loaded = cache.read_intermediate("key1", segment_id="s1")

            self.assertIsInstance(loaded, IntermediateTranslation)
            self.assertEqual(loaded.term_map, {"swirl tank": "旋流池"})

    # --- Step 3: 后验模式缓存测试 ---

    def test_posterior_pass1_key_is_independent_of_glossary_terms(self):
        from translator_app.models import Segment
        from translator_app.translation_cache import posterior_pass1_cache_key

        segment = Segment(id="s1", block_id="b1", text="The swirl tank requires maintenance.")
        key_before = posterior_pass1_cache_key(segment, "en_to_zh", "posterior-free-v1", "model-a")
        key_after = posterior_pass1_cache_key(segment, "en_to_zh", "posterior-free-v1", "model-a")

        # 词表无论怎么变，key 不变
        self.assertEqual(key_before, key_after)

    def test_posterior_pass1_key_changes_when_text_changes(self):
        from translator_app.models import Segment
        from translator_app.translation_cache import posterior_pass1_cache_key

        seg1 = Segment(id="s1", block_id="b1", text="The swirl tank requires maintenance.")
        seg2 = Segment(id="s1", block_id="b1", text="The blast furnace operates at high temperature.")
        key1 = posterior_pass1_cache_key(seg1, "en_to_zh", "posterior-free-v1", "model-a")
        key2 = posterior_pass1_cache_key(seg2, "en_to_zh", "posterior-free-v1", "model-a")

        self.assertNotEqual(key1, key2)

    def test_posterior_pass1_and_pass2_caches_stored_in_different_directories(self):
        from translator_app.translation_cache import TranslationCache

        with tempfile.TemporaryDirectory() as tmp:
            cache1 = TranslationCache(Path(tmp), namespace="pass1")
            cache2 = TranslationCache(Path(tmp), namespace="pass2")

            self.assertNotEqual(str(cache1.root), str(cache2.root))
            self.assertTrue(str(cache1.root).endswith("pass1"))
            self.assertTrue(str(cache2.root).endswith("pass2"))

    def test_posterior_pass2_key_changes_when_corrections_change(self):
        from translator_app.models import TermCorrection
        from translator_app.translation_cache import posterior_pass2_cache_key

        corrections_a = [
            TermCorrection(
                segment_id="s1",
                source_term="swirl tank",
                glossary_target="旋流池",
                intermediate_rendering="涡流池",
                policy_level="hard",
                needs_rewrite=True,
            )
        ]
        corrections_b = [
            TermCorrection(
                segment_id="s1",
                source_term="swirl tank",
                glossary_target="漩涡池",  # 不同词表目标
                intermediate_rendering="涡流池",
                policy_level="hard",
                needs_rewrite=True,
            )
        ]
        key_a = posterior_pass2_cache_key("涡流池需要维护。", corrections_a, "posterior-rewrite-v1", "model-a")
        key_b = posterior_pass2_cache_key("涡流池需要维护。", corrections_b, "posterior-rewrite-v1", "model-a")

        self.assertNotEqual(key_a, key_b)

    def test_default_namespace_is_translations_for_backward_compatibility(self):
        from translator_app.translation_cache import TranslationCache

        with tempfile.TemporaryDirectory() as tmp:
            cache = TranslationCache(Path(tmp))
            self.assertTrue(str(cache.root).endswith("translations"))


if __name__ == "__main__":
    unittest.main()
