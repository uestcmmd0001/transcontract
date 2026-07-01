import unittest


class PostEditorTests(unittest.TestCase):

    def _make_segment(self, seg_id, text):
        from translator_app.models import Segment
        return Segment(id=seg_id, block_id=f"b-{seg_id}", text=text)

    def _make_intermediate(self, seg_id, text, term_map=None):
        from translator_app.models import IntermediateTranslation
        return IntermediateTranslation(
            segment_id=seg_id,
            text=text,
            provider="mock",
            model="mock",
            term_map=term_map or {},
        )

    def _make_alignment(self, seg_id, corrections):
        from translator_app.models import AlignmentResult
        return AlignmentResult(segment_id=seg_id, corrections=corrections)

    def _make_correction(self, seg_id, source, target, rendering, needs_rewrite):
        from translator_app.models import TermCorrection
        return TermCorrection(
            segment_id=seg_id,
            source_term=source,
            glossary_target=target,
            intermediate_rendering=rendering,
            policy_level="hard",
            needs_rewrite=needs_rewrite,
            glossary_rows=[42],
        )

    def test_build_rewrite_payload_only_includes_needs_rewrite_corrections(self):
        from translator_app.post_editor import build_rewrite_payload

        segment = self._make_segment("s1", "The swirl tank requires maintenance.")
        intermediate = self._make_intermediate("s1", "涡流池需要维护。")
        alignment = self._make_alignment("s1", [
            self._make_correction("s1", "swirl tank", "旋流池", "涡流池", needs_rewrite=True),
            self._make_correction("s1", "blast furnace", "鼓风炉", "鼓风炉", needs_rewrite=False),
        ])

        payload = build_rewrite_payload(alignment, intermediate, segment)

        self.assertEqual(payload["id"], "s1")
        self.assertEqual(len(payload["term_corrections"]), 1)
        self.assertEqual(payload["term_corrections"][0]["source_term"], "swirl tank")
        self.assertIn("current_rendering", payload["term_corrections"][0])

    def test_build_rewrite_payload_omits_current_rendering_when_none(self):
        from translator_app.post_editor import build_rewrite_payload

        segment = self._make_segment("s1", "Source text.")
        intermediate = self._make_intermediate("s1", "中间译文。")
        alignment = self._make_alignment("s1", [
            self._make_correction("s1", "swirl tank", "旋流池", None, needs_rewrite=True),
        ])

        payload = build_rewrite_payload(alignment, intermediate, segment)

        self.assertNotIn("current_rendering", payload["term_corrections"][0])

    def test_run_posterior_pass_no_rewrite_needed_returns_intermediate_texts(self):
        from translator_app.models import AlignmentResult
        from translator_app.post_editor import run_posterior_pass
        from translator_app.translator import create_translator

        segments = [self._make_segment("s1", "Source.")]
        intermediates = [self._make_intermediate("s1", "中间译文。")]
        alignments = [AlignmentResult(segment_id="s1", corrections=[])]

        translator = create_translator("mock")
        final, actions = run_posterior_pass(translator, intermediates, alignments, segments, "en_to_zh")

        self.assertEqual(len(final), 1)
        self.assertEqual(final[0].text, "中间译文。")

    def test_run_posterior_pass_rewrite_needed_calls_translator(self):
        from translator_app.post_editor import run_posterior_pass
        from translator_app.translator import create_translator

        segments = [self._make_segment("s1", "The swirl tank requires maintenance.")]
        intermediates = [self._make_intermediate("s1", "涡流池需要维护。", term_map={"swirl tank": "涡流池"})]
        alignments = [self._make_alignment("s1", [
            self._make_correction("s1", "swirl tank", "旋流池", "涡流池", needs_rewrite=True),
        ])]

        translator = create_translator("mock")
        final, actions = run_posterior_pass(translator, intermediates, alignments, segments, "en_to_zh")

        # MockTranslator.rewrite_terms 会把 "涡流池" 替换为 "旋流池"
        self.assertEqual(len(final), 1)
        self.assertIn("旋流池", final[0].text)

    def test_run_posterior_pass_revision_failed_falls_back_to_intermediate(self):
        from translator_app.post_editor import run_posterior_pass

        class FailingTranslator:
            def rewrite_terms(self, payloads, direction):
                # 返回 revision_failed 决策
                results = []
                for payload in payloads:
                    from translator_app.models import TranslationResult
                    results.append((
                        TranslationResult(
                            segment_id=payload["id"],
                            text=payload["current_translation"],
                            provider="mock",
                            model="mock",
                        ),
                        [{"source_term": "", "decision": "revision_failed", "before": "", "after": "", "reason": "error"}],
                    ))
                return results

        segments = [self._make_segment("s1", "Source text.")]
        intermediates = [self._make_intermediate("s1", "中间译文（回退）。")]
        alignments = [self._make_alignment("s1", [
            self._make_correction("s1", "term", "术语", "原词", needs_rewrite=True),
        ])]

        final, actions = run_posterior_pass(FailingTranslator(), intermediates, alignments, segments, "en_to_zh")

        # 应回退到中间译文
        self.assertEqual(final[0].text, "中间译文（回退）。")
        self.assertTrue(any(a.get("decision") == "revision_failed" for a in actions))

    def test_merge_final_translations_prefers_rewrite_over_intermediate(self):
        from translator_app.models import TranslationResult
        from translator_app.post_editor import merge_final_translations

        intermediates = [self._make_intermediate("s1", "中间译文。")]
        rewrite_results = {
            "s1": TranslationResult(segment_id="s1", text="润色后译文。", provider="mock", model="mock")
        }
        merged = merge_final_translations(intermediates, rewrite_results)

        self.assertEqual(merged[0].text, "润色后译文。")

    def test_build_pass2_term_hits_uses_revised_actions_with_segment_id(self):
        from translator_app.models import Segment
        from translator_app.post_editor import build_pass2_term_hits

        actions = [{
            "segment_id": "s1",
            "source_term": "swirl tank",
            "decision": "revised",
            "before": "涡流池",
            "after": "旋流池",
            "reason": "term correction",
        }]
        segments = [Segment("s1", "b1", "The swirl tank requires maintenance.")]

        hits = build_pass2_term_hits(actions, segments)

        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].source, "swirl tank")
        self.assertEqual(hits[0].target, "旋流池")
        self.assertEqual(hits[0].start, 4)
        self.assertEqual(hits[0].end, 14)


if __name__ == "__main__":
    unittest.main()
