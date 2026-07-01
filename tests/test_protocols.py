import json
import unittest


class ProtocolTests(unittest.TestCase):
    def test_openai_compatible_request_uses_configured_endpoint_without_rejoining_path(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment
        from translator_app.translator.protocols import build_openai_compatible_request

        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="sk-secret",
            model="Qwen3.5-397B-A17B",
            protocol="openai_compatible",
        )

        request = build_openai_compatible_request(provider, [Segment(id="s1", block_id="b1", text="合同价格")], "zh_to_en", [])

        self.assertEqual(request.url, "http://192.168.48.114:4000/v1/chat/completions")
        self.assertEqual(request.headers["Authorization"], "Bearer sk-secret")
        self.assertEqual(request.json["model"], "Qwen3.5-397B-A17B")
        self.assertIn("messages", request.json)

    def test_openai_compatible_user_message_is_valid_json(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment, TermHit
        from translator_app.translator.protocols import build_openai_compatible_request

        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="sk-secret",
            model="Qwen3.5-397B-A17B",
            protocol="openai_compatible",
        )

        request = build_openai_compatible_request(
            provider,
            [Segment(id="s1", block_id="b1", text="合同价格")],
            "zh_to_en",
            [TermHit(segment_id="s1", source="合同价格", target="Contract Price", start=0, end=4, direction="zh_to_en")],
        )
        user_content = request.json["messages"][1]["content"]

        parsed = json.loads(user_content)

        self.assertEqual(parsed["direction"], "zh_to_en")
        self.assertEqual(parsed["segments"][0]["text"], "合同价格")
        self.assertIn("Contract Price", parsed["glossary_instruction"])

    def test_openai_compatible_request_uses_versioned_contract_prompt(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment
        from translator_app.prompt import PROMPT_VERSION
        from translator_app.translator.protocols import build_openai_compatible_request

        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="sk-secret",
            model="Qwen3.5-397B-A17B",
            protocol="openai_compatible",
        )

        request = build_openai_compatible_request(
            provider,
            [Segment(id="s1", block_id="b1", text="合同价格")],
            "zh_to_en",
            [],
        )
        system_prompt = request.json["messages"][0]["content"]
        user_payload = json.loads(request.json["messages"][1]["content"])

        self.assertEqual(user_payload["prompt_version"], PROMPT_VERSION)
        self.assertIn("terminology", system_prompt.lower())
        self.assertIn("numbers", system_prompt.lower())
        self.assertIn("JSON", system_prompt)

    def test_openai_compatible_request_can_include_read_only_context(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment
        from translator_app.translator.protocols import build_openai_compatible_request

        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="sk-secret",
            model="Qwen3.5-397B-A17B",
            protocol="openai_compatible",
        )

        request = build_openai_compatible_request(
            provider,
            [Segment(id="s2", block_id="b1", text="For the supply of")],
            "zh_to_en",
            [],
            context_segments=[Segment(id="s1", block_id="b1", text="Supply Contract"), Segment(id="s3", block_id="b1", text="Equipment and services")],
        )
        user_payload = json.loads(request.json["messages"][1]["content"])

        self.assertIn("context", user_payload)
        self.assertEqual([item["id"] for item in user_payload["context"]], ["s1", "s3"])
        self.assertEqual(user_payload["segments"][0]["id"], "s2")
        self.assertEqual(user_payload["context"][0]["text"], "Supply Contract")

    def test_protocol_dispatch_rejects_anthropic_native_until_implemented(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment
        from translator_app.translator.protocols import build_request

        provider = ProviderConfig(
            name="claudecode",
            base_url="https://ai.lt4net.org/",
            api_key="sk-secret",
            model="claude",
            protocol="anthropic_native",
        )

        with self.assertRaisesRegex(NotImplementedError, "anthropic_native"):
            build_request(provider, [Segment(id="s1", block_id="b1", text="合同价格")], "zh_to_en", [])


    def test_correction_mode_request_uses_correction_instructions(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment, TermHit
        from translator_app.translator.protocols import build_openai_compatible_request

        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="sk-secret",
            model="Qwen3.5-397B-A17B",
            protocol="openai_compatible",
        )

        request = build_openai_compatible_request(
            provider,
            [Segment(id="s1", block_id="b1", text="Price")],
            "zh_to_en",
            [TermHit(segment_id="s1", source="合同价格", target="Contract Price", start=0, end=4, direction="zh_to_en")],
            mode="correction",
        )
        system_prompt = request.json["messages"][0]["content"]

        self.assertIn("correction", system_prompt.lower())
        self.assertIn("missing", system_prompt.lower())
        self.assertIn("keep", system_prompt.lower())

    def test_protocol_dispatch_rejects_auto_until_resolved(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment
        from translator_app.translator.protocols import build_request

        provider = ProviderConfig(
            name="claudecode",
            base_url="https://ai.lt4net.org/",
            api_key="sk-secret",
            model="claude",
            protocol="auto",
        )

        with self.assertRaisesRegex(ValueError, "protocol auto is not resolved"):
            build_request(provider, [Segment(id="s1", block_id="b1", text="合同价格")], "zh_to_en", [])

    # --- Step 2: 后验模式 protocol 测试 ---

    def _make_provider(self):
        from translator_app.config import ProviderConfig
        return ProviderConfig(
            name="qwen",
            base_url="http://192.168.55.66:8085/v1/chat/completions",
            api_key="sk-secret",
            model="Qwen3-80B",
            protocol="openai_compatible",
        )

    def test_translate_free_request_has_no_glossary_instruction(self):
        import json
        from translator_app.models import Segment
        from translator_app.translator.protocols import build_translate_free_request

        provider = self._make_provider()
        seg = Segment(id="s1", block_id="b1", text="The swirl tank requires maintenance.")
        request = build_translate_free_request(provider, [seg], "en_to_zh")

        user_content = json.loads(request.json["messages"][1]["content"])
        self.assertNotIn("glossary_instruction", user_content)
        self.assertEqual(user_content["mode"], "translate_free")
        self.assertEqual(len(user_content["segments"]), 1)
        self.assertEqual(user_content["segments"][0]["id"], "s1")

    def test_translate_free_request_system_prompt_mentions_term_map(self):
        from translator_app.models import Segment
        from translator_app.translator.protocols import build_translate_free_request

        provider = self._make_provider()
        seg = Segment(id="s1", block_id="b1", text="The swirl tank requires maintenance.")
        request = build_translate_free_request(provider, [seg], "en_to_zh")

        system_content = request.json["messages"][0]["content"]
        self.assertIn("term_map", system_content)
        self.assertNotIn("Follow the provided terminology", system_content)

    def test_term_rewrite_request_contains_term_corrections(self):
        import json
        from translator_app.translator.protocols import build_term_rewrite_request

        provider = self._make_provider()
        payloads = [
            {
                "id": "s1",
                "source": "The swirl tank requires maintenance.",
                "current_translation": "涡流池需要维护。",
                "term_corrections": [
                    {
                        "source_term": "swirl tank",
                        "current_rendering": "涡流池",
                        "required_term": "旋流池",
                        "policy_level": "hard",
                    }
                ],
            }
        ]
        request = build_term_rewrite_request(provider, payloads, "en_to_zh")

        user_content = json.loads(request.json["messages"][1]["content"])
        self.assertEqual(user_content["mode"], "term_rewrite")
        seg = user_content["segments"][0]
        self.assertEqual(seg["id"], "s1")
        self.assertIn("term_corrections", seg)
        self.assertEqual(seg["term_corrections"][0]["required_term"], "旋流池")

    def test_term_rewrite_system_prompt_requires_actions_with_decision_and_reason(self):
        from translator_app.translator.protocols import build_term_rewrite_request

        provider = self._make_provider()
        request = build_term_rewrite_request(provider, [], "en_to_zh")

        system_content = request.json["messages"][0]["content"]
        self.assertIn("decision", system_content)
        self.assertIn("reason", system_content)
        self.assertIn("revised", system_content)
        self.assertIn("model_better", system_content)

    def test_term_rewrite_system_prompt_adapts_to_zh_to_en(self):
        from translator_app.translator.protocols import build_term_rewrite_request

        provider = self._make_provider()
        request = build_term_rewrite_request(provider, [], "zh_to_en")

        system_content = request.json["messages"][0]["content"]
        self.assertIn("original Chinese text", system_content)
        self.assertIn("existing English translation", system_content)
        self.assertIn("required English term", system_content)

    def test_build_request_routes_translate_free_to_correct_builder(self):
        import json
        from translator_app.models import Segment
        from translator_app.translator.protocols import build_request

        provider = self._make_provider()
        seg = Segment(id="s1", block_id="b1", text="Test segment.")
        request = build_request(provider, [seg], "en_to_zh", [], mode="translate_free")

        user_content = json.loads(request.json["messages"][1]["content"])
        self.assertEqual(user_content["mode"], "translate_free")
        self.assertNotIn("glossary_instruction", user_content)


if __name__ == "__main__":
    unittest.main()
