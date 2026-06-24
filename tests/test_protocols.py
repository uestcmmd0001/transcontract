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
        self.assertEqual(parsed["terms"][0]["target"], "Contract Price")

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


if __name__ == "__main__":
    unittest.main()
