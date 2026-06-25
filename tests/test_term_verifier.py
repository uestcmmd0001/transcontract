import unittest


class TermVerifierTests(unittest.TestCase):
    def test_reports_missing_target_term(self):
        from translator_app.models import TermHit, TranslationResult
        from translator_app.term_verifier import verify_translation_terms

        hit = TermHit(
            segment_id="s1",
            source="气垫带式输送机",
            target="air cushion belt conveyor",
            start=0,
            end=7,
            direction="zh_to_en",
        )
        result = TranslationResult(segment_id="s1", text="The conveyor shall comply.", provider="mock", model="mock")

        report = verify_translation_terms([result], [hit])

        self.assertEqual(report.total_hits, 1)
        self.assertEqual(report.missing_count, 1)
        self.assertEqual(report.missing[0].target, "air cushion belt conveyor")

    def test_uses_english_word_boundaries_for_target_terms(self):
        from translator_app.models import TermHit, TranslationResult
        from translator_app.term_verifier import verify_translation_terms

        hit = TermHit(
            segment_id="s1",
            source="seat",
            target="座圈",
            start=0,
            end=4,
            direction="en_to_zh",
        )
        bad = TranslationResult(segment_id="s1", text="这个seating部件需要检查。", provider="mock", model="mock")
        good = TranslationResult(segment_id="s2", text="该部件为座圈。", provider="mock", model="mock")
        good_hit = TermHit(segment_id="s2", source="seat", target="座圈", start=0, end=4, direction="en_to_zh")

        bad_report = verify_translation_terms([bad], [hit])
        good_report = verify_translation_terms([good], [good_hit])

        self.assertEqual(bad_report.missing_count, 1)
        self.assertEqual(good_report.missing_count, 0)

    def test_english_target_does_not_match_inside_longer_word(self):
        from translator_app.models import TermHit, TranslationResult
        from translator_app.term_verifier import verify_translation_terms

        hit = TermHit(
            segment_id="s1",
            source="座圈",
            target="seat",
            start=0,
            end=2,
            direction="zh_to_en",
        )
        result = TranslationResult(segment_id="s1", text="The seating part is checked.", provider="mock", model="mock")

        report = verify_translation_terms([result], [hit])

        self.assertEqual(report.missing_count, 1)

    def test_english_target_matches_common_inflections(self):
        from translator_app.models import TermHit, TranslationResult
        from translator_app.term_verifier import verify_translation_terms

        hit = TermHit("s1", "制造", "manufacture", 0, 2, "zh_to_en")
        result = TranslationResult(
            segment_id="s1",
            text="The equipment is specially manufactured for this contract.",
            provider="mock",
            model="mock",
        )

        report = verify_translation_terms([result], [hit])

        self.assertEqual(report.missing_count, 0)

    def test_english_target_matches_compound_spacing_variants(self):
        from translator_app.models import TermHit, TranslationResult
        from translator_app.term_verifier import verify_translation_terms

        hit = TermHit("s1", "试运行", "commissioningoperation", 0, 3, "zh_to_en")
        result = TranslationResult(
            segment_id="s1",
            text="Commissioning operation shall be completed before acceptance.",
            provider="mock",
            model="mock",
        )

        report = verify_translation_terms([result], [hit])

        self.assertEqual(report.missing_count, 0)

    def test_english_target_uses_contract_synonym_whitelist(self):
        from translator_app.models import TermHit, TranslationResult
        from translator_app.term_verifier import verify_translation_terms

        hit = TermHit("s1", "附件", "attachment", 0, 2, "zh_to_en")
        result = TranslationResult(
            segment_id="s1",
            text="The delivery schedule is specified in Annex 12.",
            provider="mock",
            model="mock",
        )

        report = verify_translation_terms([result], [hit])

        self.assertEqual(report.missing_count, 0)

    def test_correct_missing_terms_survives_correction_failure(self):
        from translator_app.models import TermHit, TranslationResult
        from translator_app.term_verifier import correct_missing_terms

        class FailingTranslator:
            def correct_terms(self, translations, missing_terms, direction):
                raise RuntimeError("correction gateway down")

        translations = [
            TranslationResult(segment_id="s1", text="Price", provider="mock", model="mock"),
        ]
        hits = [
            TermHit("s1", "合同价格", "Contract Price", 0, 4, "zh_to_en"),
        ]

        corrected, report = correct_missing_terms(translations, hits, "zh_to_en", FailingTranslator())

        self.assertEqual(corrected[0].text, "Price")
        self.assertEqual(report.missing_count, 1)
        self.assertEqual(report.correction_count, 0)
        self.assertEqual(report.correction_failed_count, 1)

    def test_correct_missing_terms_uses_translator_and_revalidates(self):
        from translator_app.models import TermHit, TranslationResult
        from translator_app.term_verifier import correct_missing_terms

        class CorrectingTranslator:
            def correct_terms(self, translations, missing_terms, direction):
                return [
                    TranslationResult(
                        segment_id="s1",
                        text="Contract Price",
                        provider="mock",
                        model="mock",
                    )
                ]

        translations = [
            TranslationResult(segment_id="s1", text="Price", provider="mock", model="mock"),
        ]
        hits = [
            TermHit("s1", "合同价格", "Contract Price", 0, 4, "zh_to_en"),
        ]

        corrected, report = correct_missing_terms(translations, hits, "zh_to_en", CorrectingTranslator())

        self.assertEqual(corrected[0].text, "Contract Price")
        self.assertEqual(report.missing_count, 0)
        self.assertEqual(report.correction_count, 1)

    def test_correction_report_distinguishes_attempted_and_rescued_terms(self):
        from translator_app.models import TermHit, TranslationResult
        from translator_app.term_verifier import correct_missing_terms

        class PartiallyCorrectingTranslator:
            def correct_terms(self, translations, missing_terms, direction):
                return [
                    TranslationResult("s1", "Contract Price", "mock", "mock"),
                    TranslationResult("s2", "Still missing", "mock", "mock"),
                ]

        translations = [
            TranslationResult("s1", "Price", "mock", "mock"),
            TranslationResult("s2", "Date", "mock", "mock"),
        ]
        hits = [
            TermHit("s1", "合同价格", "Contract Price", 0, 4, "zh_to_en"),
            TermHit("s2", "交货日期", "Delivery Date", 0, 4, "zh_to_en"),
        ]

        corrected, report = correct_missing_terms(translations, hits, "zh_to_en", PartiallyCorrectingTranslator())
        payload = report.to_dict()

        self.assertEqual(report.correction_count, 2)
        self.assertEqual(report.corrected_term_count, 1)
        self.assertEqual(report.correction_still_missing_count, 1)
        self.assertEqual(payload["corrected_term_count"], 1)
        self.assertEqual(payload["correction_still_missing_count"], 1)
        self.assertEqual([item.segment_id for item in report.missing], ["s2"])


if __name__ == "__main__":
    unittest.main()
