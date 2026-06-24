import unittest


class TermPolicyTests(unittest.TestCase):
    def test_quality_assessment_flags_programmatic_low_quality_targets(self):
        from translator_app.models import TermHit
        from translator_app.term_policy import assess_term_quality

        numeric = assess_term_quality(TermHit("s1", "术语", "8.26", 0, 2, "zh_to_en"))
        chinese_punctuation = assess_term_quality(TermHit("s1", "供应", "feed（mecc.）", 0, 2, "zh_to_en"))
        valid = assess_term_quality(TermHit("s1", "合同价格", "Contract Price", 0, 4, "zh_to_en"))

        self.assertEqual(numeric.label, "low_quality")
        self.assertEqual(numeric.reason, "target_numeric_or_clause")
        self.assertEqual(chinese_punctuation.label, "low_quality")
        self.assertEqual(chinese_punctuation.reason, "target_contains_cjk_punctuation")
        self.assertEqual(valid.label, "valid")
        self.assertEqual(valid.reason, "")

    def test_policy_uses_single_quality_source_for_filtered_terms(self):
        from translator_app.models import TermHit
        from translator_app.term_policy import apply_term_policy

        hits = [
            TermHit("s1", "术语", "8.26", 0, 2, "zh_to_en", glossary_rows=[10]),
            TermHit("s1", "合同价格", "Contract Price", 3, 7, "zh_to_en", glossary_rows=[11]),
        ]

        decision = apply_term_policy(hits)

        self.assertEqual([hit.source for hit in decision.hard_terms], ["合同价格"])
        self.assertEqual(decision.filtered_terms[0].source, "术语")
        self.assertEqual(decision.filtered_terms[0].filter_reason, "target_numeric_or_clause")

    def test_multi_candidate_targets_become_soft_not_hard_constraints(self):
        from translator_app.models import TermHit
        from translator_app.term_policy import apply_term_policy

        hits = [
            TermHit("s1", "规定", "prescribe, require", 0, 2, "zh_to_en", glossary_rows=[20]),
        ]

        decision = apply_term_policy(hits)

        self.assertEqual(decision.hard_terms, [])
        self.assertEqual(decision.soft_terms[0].source, "规定")
        self.assertEqual(decision.soft_terms[0].policy_reason, "target_multi_candidate")

    def test_short_chinese_generic_single_word_targets_become_soft(self):
        from translator_app.models import TermHit
        from translator_app.term_policy import assess_term_quality

        range_term = assess_term_quality(TermHit("s1", "范围", "range", 0, 2, "zh_to_en"))
        date_term = assess_term_quality(TermHit("s1", "日期", "date", 0, 2, "zh_to_en"))
        specific_term = assess_term_quality(TermHit("s1", "合同价格", "Contract Price", 0, 4, "zh_to_en"))

        self.assertEqual(range_term.label, "soft")
        self.assertEqual(range_term.reason, "short_source_generic_target")
        self.assertEqual(date_term.label, "soft")
        self.assertEqual(specific_term.label, "valid")

    def test_english_side_glued_or_malformed_targets_are_low_quality(self):
        from translator_app.models import TermHit
        from translator_app.term_policy import assess_term_quality

        cases = [
            ("轧制工", "milloperator", "target_suspicious_glued_token"),
            ("特征", "characteristicfeature", "target_suspicious_glued_token"),
            ("工业", "qualityof industrial installationengineering", "target_contains_glued_function_word"),
        ]

        for source, target, reason in cases:
            with self.subTest(target=target):
                quality = assess_term_quality(TermHit("s1", source, target, 0, len(source), "zh_to_en"))
                self.assertEqual(quality.label, "low_quality")
                self.assertEqual(quality.reason, reason)

    def test_short_chinese_generic_bad_style_targets_become_soft(self):
        from translator_app.models import TermHit
        from translator_app.term_policy import assess_term_quality

        info = assess_term_quality(TermHit("s1", "信息", "Info", 0, 2, "zh_to_en"))
        store = assess_term_quality(TermHit("s1", "存储", "store", 0, 2, "zh_to_en"))
        equipment = assess_term_quality(TermHit("s1", "设备", "equipment", 0, 2, "zh_to_en"))
        development = assess_term_quality(TermHit("s1", "发展", "development", 0, 2, "zh_to_en"))

        self.assertEqual(info.label, "soft")
        self.assertEqual(info.reason, "short_source_generic_target")
        self.assertEqual(store.label, "soft")
        self.assertEqual(store.reason, "short_source_generic_target")
        self.assertEqual(equipment.label, "valid")
        self.assertEqual(development.label, "valid")

    def test_glued_function_word_does_not_misclassify_valid_words(self):
        from translator_app.models import TermHit
        from translator_app.term_policy import assess_term_quality

        valid_targets = [
            ("信息", "information"),
            ("国际贸易术语", "INCOTERMS"),
            ("瞬时", "instantaneous"),
            ("制粒", "granulation"),
            ("叉车", "forklift"),
        ]

        for source, target in valid_targets:
            with self.subTest(target=target):
                quality = assess_term_quality(TermHit("s1", source, target, 0, len(source), "zh_to_en"))
                self.assertEqual(quality.label, "valid")

    def test_glued_function_word_still_flags_real_glued_terms(self):
        from translator_app.models import TermHit
        from translator_app.term_policy import assess_term_quality

        low_quality_targets = [
            ("空气炮", "aircannon", "target_suspicious_glued_token"),
            ("皮带张紧", "belttension", "target_suspicious_glued_token"),
            ("工业", "qualityof industrial installationengineering", "target_contains_glued_function_word"),
            ("液压站", "hydraulicstation", "target_suspicious_glued_token"),
        ]

        for source, target, reason in low_quality_targets:
            with self.subTest(target=target):
                quality = assess_term_quality(TermHit("s1", source, target, 0, len(source), "zh_to_en"))
                self.assertEqual(quality.label, "low_quality")
                self.assertEqual(quality.reason, reason)

    def test_incoterms_remains_hard_injected_not_filtered(self):
        from translator_app.models import TermHit
        from translator_app.term_policy import apply_term_policy

        hit = TermHit("s1", "国际贸易术语", "INCOTERMS", 0, 6, "zh_to_en", glossary_rows=[42])

        decision = apply_term_policy([hit])

        self.assertEqual([item.target for item in decision.hard_terms], ["INCOTERMS"])
        self.assertEqual(decision.filtered_terms, [])
        self.assertEqual(decision.soft_terms, [])

    def test_real_word_glued_compounds_are_low_quality_without_hardcoding_terms(self):
        from translator_app.models import TermHit
        from translator_app.term_policy import assess_term_quality

        cases = [
            ("试运行", "commissioningoperation"),
            ("原料", "rawmaterial"),
        ]

        for source, target in cases:
            with self.subTest(target=target):
                quality = assess_term_quality(TermHit("s1", source, target, 0, len(source), "zh_to_en"))
                self.assertEqual(quality.label, "low_quality")
                self.assertEqual(quality.reason, "target_glued_known_words")

    def test_plc_wrapper_noise_and_embedded_zero_noise_are_low_quality(self):
        from translator_app.models import TermHit
        from translator_app.term_policy import assess_term_quality

        cases = [
            ("说明", "PLC-designation PLC", "target_repeated_abbreviation_noise"),
            ("地址", "PLC address PLC", "target_repeated_abbreviation_noise"),
            ("类设备", "class 0equipment 0", "target_contains_embedded_numeric_noise"),
        ]

        for source, target, reason in cases:
            with self.subTest(target=target):
                quality = assess_term_quality(TermHit("s1", source, target, 0, len(source), "zh_to_en"))
                self.assertEqual(quality.label, "low_quality")
                self.assertEqual(quality.reason, reason)


if __name__ == "__main__":
    unittest.main()
