import unittest


class TermAlignerTests(unittest.TestCase):

    def _make_intermediate(self, seg_id, text, term_map=None):
        from translator_app.models import IntermediateTranslation
        return IntermediateTranslation(
            segment_id=seg_id,
            text=text,
            provider="mock",
            model="mock",
            term_map=term_map or {},
        )

    def _make_hit(self, seg_id, source, target, policy_level="hard"):
        from translator_app.models import TermHit
        hit = TermHit(
            segment_id=seg_id,
            source=source,
            target=target,
            start=0,
            end=len(source),
            direction="en_to_zh",
            glossary_rows=[42],
        )
        setattr(hit, "policy_level", policy_level)
        return hit

    def test_align_segment_term_map_hit_marks_needs_rewrite_when_different(self):
        from translator_app.term_aligner import align_segment

        intermediate = self._make_intermediate(
            "s1",
            "涡流池应定期维护。",
            term_map={"swirl tank": "涡流池"},
        )
        hit = self._make_hit("s1", "swirl tank", "旋流池")
        result = align_segment(intermediate, [hit])

        self.assertEqual(len(result.corrections), 1)
        correction = result.corrections[0]
        self.assertEqual(correction.intermediate_rendering, "涡流池")
        self.assertEqual(correction.glossary_target, "旋流池")
        self.assertTrue(correction.needs_rewrite)

    def test_align_segment_already_correct_via_fallback_exact_target_rendering(self):
        from translator_app.term_aligner import align_segment

        intermediate = self._make_intermediate(
            "s1",
            "旋流池应定期维护。",
            term_map={},
        )
        hit = self._make_hit("s1", "swirl tank", "旋流池")
        result = align_segment(intermediate, [hit])

        correction = result.corrections[0]
        self.assertFalse(correction.needs_rewrite)
        self.assertEqual(correction.intermediate_rendering, "旋流池")

    def test_align_segment_missing_term_map_extracts_candidate_for_rewrite_prompt(self):
        from translator_app.term_aligner import align_segment

        intermediate = self._make_intermediate(
            "s1",
            "涡流池应定期维护。",
            term_map={},
        )
        hit = self._make_hit("s1", "swirl tank", "旋流池")
        result = align_segment(intermediate, [hit])

        correction = result.corrections[0]
        self.assertTrue(correction.needs_rewrite)
        self.assertEqual(correction.intermediate_rendering, "涡流池")

    def test_align_segment_does_not_treat_target_inside_longer_chinese_term_as_correct(self):
        from translator_app.term_aligner import align_segment

        intermediate = self._make_intermediate(
            "s1",
            "冷却水泵应保持运行。",
            term_map={},
        )
        hit = self._make_hit("s1", "cooling water", "冷却水")
        result = align_segment(intermediate, [hit])

        correction = result.corrections[0]
        self.assertTrue(correction.needs_rewrite)

    def test_align_segment_term_map_hit_naturally_correct(self):
        from translator_app.term_aligner import align_segment

        intermediate = self._make_intermediate(
            "s1",
            "鼓风炉在高温下运作。",
            term_map={"blast furnace": "鼓风炉"},
        )
        hit = self._make_hit("s1", "blast furnace", "鼓风炉")
        result = align_segment(intermediate, [hit])

        correction = result.corrections[0]
        self.assertEqual(correction.intermediate_rendering, "鼓风炉")
        self.assertFalse(correction.needs_rewrite)

    def test_align_segment_empty_hits_returns_empty_corrections(self):
        from translator_app.term_aligner import align_segment

        intermediate = self._make_intermediate("s1", "这是一段没有术语的文本。")
        result = align_segment(intermediate, [])

        self.assertEqual(result.segment_id, "s1")
        self.assertEqual(result.corrections, [])
        self.assertFalse(result.has_rewrite_needed)

    def test_align_all_counts_segments_correctly(self):
        from translator_app.term_aligner import align_all

        intermediates = [
            self._make_intermediate("s1", "旋流池应定期维护。", term_map={"swirl tank": "旋流池"}),
            self._make_intermediate("s2", "涡流槽应清洁。", term_map={"swirl tank": "涡流槽"}),
            self._make_intermediate("s3", "无术语内容。"),
        ]
        hits = [
            self._make_hit("s1", "swirl tank", "旋流池"),  # already_ok
            self._make_hit("s2", "swirl tank", "旋流池"),  # needs_rewrite (涡流槽 ≠ 旋流池)
            # s3 无 hits
        ]
        results = align_all(intermediates, hits)

        self.assertEqual(len(results), 3)
        needs_rewrite = [r for r in results if r.has_rewrite_needed]
        pass_through = [r for r in results if not r.has_rewrite_needed]
        self.assertEqual(len(needs_rewrite), 1)
        self.assertEqual(len(pass_through), 2)

    def test_align_segment_hyphenated_key_normalization(self):
        from translator_app.term_aligner import align_segment

        # term_map key 用 "blast-furnace"，source_term 用 "blast furnace"
        intermediate = self._make_intermediate(
            "s1",
            "高炉运作。",
            term_map={"blast-furnace": "高炉"},
        )
        hit = self._make_hit("s1", "blast furnace", "鼓风炉")
        result = align_segment(intermediate, [hit])

        correction = result.corrections[0]
        self.assertEqual(correction.intermediate_rendering, "高炉")
        self.assertTrue(correction.needs_rewrite)


if __name__ == "__main__":
    unittest.main()
