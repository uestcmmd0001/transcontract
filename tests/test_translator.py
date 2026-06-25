import unittest
import tempfile
import threading
import time
from pathlib import Path


class TranslatorTests(unittest.TestCase):
    def test_mock_translator_returns_traceable_results(self):
        from translator_app.models import Segment
        from translator_app.translator import create_translator

        translator = create_translator("mock")
        results = translator.translate_segments([Segment(id="s1", block_id="b1", text="合同价格")], "zh_to_en", [])

        self.assertEqual(results[0].segment_id, "s1")
        self.assertEqual(results[0].provider, "mock")
        self.assertIn("合同价格", results[0].text)

    def test_mock_translator_correct_terms_appends_missing_targets(self):
        from translator_app.models import Segment, TermHit, TranslationResult
        from translator_app.translator import create_translator

        translator = create_translator("mock")
        corrected = translator.correct_terms(
            [TranslationResult(segment_id="s1", text="Price", provider="mock", model="mock")],
            [TermHit(segment_id="s1", source="合同价格", target="Contract Price", start=0, end=4, direction="zh_to_en")],
            "zh_to_en",
        )

        self.assertEqual(corrected[0].text, "Price Contract Price")

    def test_factory_accepts_three_real_provider_names(self):
        from translator_app.config import load_config
        from translator_app.translator import create_translator

        config = load_config(env={"QWEN_API_KEY": "sk-secret"})

        for provider in ["qwen", "openai", "claudecode"]:
            translator = create_translator(provider, config=config)
            self.assertEqual(translator.provider_name, provider)

    def test_factory_passes_configured_batch_size_to_http_translator(self):
        from translator_app.config import load_config
        from translator_app.translator import create_translator

        config = load_config(env={"QWEN_API_KEY": "sk-secret", "LLM_BATCH_SIZE": "3"})

        translator = create_translator("qwen", config=config)

        self.assertEqual(translator.batch_size, 3)

    def test_factory_passes_configured_cache_dir_to_http_translator(self):
        from translator_app.config import load_config
        from translator_app.translator import create_translator

        config = load_config(env={"QWEN_API_KEY": "sk-secret", "CACHE_DIR": "/tmp/transcontract-test-cache"})

        translator = create_translator("qwen", config=config)

        self.assertEqual(str(translator.cache.root), "/tmp/transcontract-test-cache/translations")

    def test_factory_passes_configured_max_concurrency_to_http_translator(self):
        from translator_app.config import load_config
        from translator_app.translator import create_translator

        config = load_config(env={"QWEN_API_KEY": "sk-secret", "LLM_MAX_CONCURRENCY": "4"})

        translator = create_translator("qwen", config=config)

        self.assertEqual(translator.max_concurrency, 4)

    def test_http_translator_parses_openai_compatible_response(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment
        from translator_app.translator.base import HttpTranslator

        class FakeHttpClient:
            def __init__(self):
                self.calls = []

            def post(self, url, headers, json, timeout):
                self.calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
                return {
                    "choices": [
                        {
                            "message": {
                                "content": '[{"id":"s1","translation":"Contract Price"}]'
                            }
                        }
                    ]
                }

        client = FakeHttpClient()
        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="sk-secret",
            model="Qwen3.5-397B-A17B",
            protocol="openai_compatible",
        )

        translator = HttpTranslator(provider, http_client=client, timeout=10)
        results = translator.translate_segments([Segment(id="s1", block_id="b1", text="合同价格")], "zh_to_en", [])

        self.assertEqual(results[0].text, "Contract Price")
        self.assertEqual(results[0].provider, "qwen")
        self.assertEqual(client.calls[0]["url"], "http://192.168.48.114:4000/v1/chat/completions")
        self.assertEqual(client.calls[0]["headers"]["Authorization"], "Bearer sk-secret")

    def test_http_translator_falls_back_to_plain_text_for_single_segment(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment
        from translator_app.translator.base import HttpTranslator

        class FakeHttpClient:
            def post(self, url, headers, json, timeout):
                return {"choices": [{"message": {"content": "Contract Price"}}]}

        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="sk-secret",
            model="Qwen3.5-397B-A17B",
            protocol="openai_compatible",
        )

        translator = HttpTranslator(provider, http_client=FakeHttpClient(), timeout=10)
        results = translator.translate_segments([Segment(id="s1", block_id="b1", text="合同价格")], "zh_to_en", [])

        self.assertEqual(results[0].text, "Contract Price")

    def test_http_translator_splits_batch_when_json_repair_fails(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment
        from translator_app.translator.base import HttpTranslator

        class FakeHttpClient:
            def __init__(self):
                self.calls = 0

            def post(self, url, headers, json, timeout):
                self.calls += 1
                if self.calls == 1:
                    return {"choices": [{"message": {"content": "not json"}}]}
                segment_id = "s1" if self.calls == 2 else "s2"
                text = "Contract Price" if segment_id == "s1" else "Delivery Date"
                return {
                    "choices": [
                        {
                            "message": {
                                "content": f'[{{"id":"{segment_id}","translation":"{text}"}}]'
                            }
                        }
                    ]
                }

        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="sk-secret",
            model="Qwen3.5-397B-A17B",
            protocol="openai_compatible",
        )
        translator = HttpTranslator(provider, http_client=FakeHttpClient(), timeout=10)

        results = translator.translate_segments(
            [
                Segment(id="s1", block_id="b1", text="合同价格"),
                Segment(id="s2", block_id="b2", text="交货日期"),
            ],
            "zh_to_en",
            [],
        )

        self.assertEqual([item.text for item in results], ["Contract Price", "Delivery Date"])

    def test_http_translator_marks_single_segment_failure_without_stopping_batch(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment
        from translator_app.translator.base import HttpTranslator

        class FakeHttpClient:
            def __init__(self):
                self.calls = 0

            def post(self, url, headers, json, timeout):
                self.calls += 1
                if self.calls == 1:
                    return {"choices": [{"message": {"content": "not json"}}]}
                if self.calls == 2:
                    raise RuntimeError("gateway timeout")
                return {
                    "choices": [
                        {
                            "message": {
                                "content": '[{"id":"s2","translation":"Delivery Date"}]'
                            }
                        }
                    ]
                }

        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="sk-secret",
            model="Qwen3.5-397B-A17B",
            protocol="openai_compatible",
        )
        translator = HttpTranslator(provider, http_client=FakeHttpClient(), timeout=10)

        results = translator.translate_segments(
            [
                Segment(id="s1", block_id="b1", text="合同价格"),
                Segment(id="s2", block_id="b2", text="交货日期"),
            ],
            "zh_to_en",
            [],
        )

        self.assertEqual(results[0].segment_id, "s1")
        self.assertEqual(results[0].raw_status, "failed")
        self.assertIn("gateway timeout", results[0].error)
        self.assertEqual(results[1].text, "Delivery Date")

    def test_openai_request_rejects_non_ascii_api_key_before_http_call(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment
        from translator_app.translator.protocols import build_openai_compatible_request

        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="你的千问API_KEY",
            model="Qwen3.5-397B-A17B",
            protocol="openai_compatible",
        )

        with self.assertRaisesRegex(ValueError, "QWEN_API_KEY must contain only ASCII characters"):
            build_openai_compatible_request(
                provider,
                [Segment(id="s1", block_id="b1", text="合同价格")],
                "zh_to_en",
                [],
            )

    def test_http_translator_does_not_isolate_configuration_errors_as_segment_failures(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment
        from translator_app.translator.base import HttpTranslator

        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="你的千问API_KEY",
            model="Qwen3.5-397B-A17B",
            protocol="openai_compatible",
        )
        translator = HttpTranslator(provider, timeout=10)

        with self.assertRaisesRegex(ValueError, "QWEN_API_KEY must contain only ASCII characters"):
            translator.translate_segments(
                [Segment(id="s1", block_id="b1", text="合同价格")],
                "zh_to_en",
                [],
            )

    def test_http_translator_isolates_malformed_response_as_segment_failure(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment
        from translator_app.translator.base import HttpTranslator

        class FakeHttpClient:
            def post(self, url, headers, json, timeout):
                return {"error": {"message": "bad gateway payload"}}

        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="sk-secret",
            model="Qwen3.5-397B-A17B",
            protocol="openai_compatible",
        )
        translator = HttpTranslator(provider, http_client=FakeHttpClient(), timeout=10)

        results = translator.translate_segments(
            [Segment(id="s1", block_id="b1", text="合同价格")],
            "zh_to_en",
            [],
        )

        self.assertEqual(results[0].segment_id, "s1")
        self.assertEqual(results[0].raw_status, "failed")
        self.assertIn("bad gateway payload", results[0].error)

    def test_http_translator_sends_initial_requests_in_configured_batches(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment
        from translator_app.translator.base import HttpTranslator

        class FakeHttpClient:
            def __init__(self):
                self.batch_sizes = []

            def post(self, url, headers, json, timeout):
                import json as json_module

                user_content = json["messages"][1]["content"]
                payload = json_module.loads(user_content)
                segments = payload["segments"]
                self.batch_sizes.append(len(segments))
                rows = [
                    {"id": segment["id"], "translation": f"translated {segment['id']}"}
                    for segment in segments
                ]
                return {"choices": [{"message": {"content": json_module.dumps(rows)}}]}

        client = FakeHttpClient()
        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="sk-secret",
            model="Qwen3.5-397B-A17B",
            protocol="openai_compatible",
        )
        translator = HttpTranslator(provider, http_client=client, timeout=10, batch_size=2)

        results = translator.translate_segments(
            [Segment(id=f"s{index}", block_id=f"b{index}", text=f"文本{index}") for index in range(5)],
            "zh_to_en",
            [],
        )

        self.assertEqual(client.batch_sizes, [2, 2, 1])
        self.assertEqual([item.text for item in results], [
            "translated s0",
            "translated s1",
            "translated s2",
            "translated s3",
            "translated s4",
        ])

    def test_http_translator_batches_on_semantic_boundaries_when_possible(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment
        from translator_app.translator.base import HttpTranslator

        class FakeHttpClient:
            def __init__(self):
                self.batch_ids = []

            def post(self, url, headers, json, timeout):
                import json as json_module

                payload = json_module.loads(json["messages"][1]["content"])
                self.batch_ids.append([segment["id"] for segment in payload["segments"]])
                rows = [
                    {"id": segment["id"], "translation": f"translated {segment['id']}"}
                    for segment in payload["segments"]
                ]
                return {"choices": [{"message": {"content": json_module.dumps(rows)}}]}

        client = FakeHttpClient()
        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="sk-secret",
            model="Qwen3.5-A17B",
            protocol="openai_compatible",
        )
        translator = HttpTranslator(provider, http_client=client, timeout=10, batch_size=2)

        translator.translate_segments(
            [
                Segment(id="s0", block_id="b1", text="SUPPLY CONTRACT."),
                Segment(id="s1", block_id="b1", text="For the supply of"),
                Segment(id="s2", block_id="b1", text="equipment and services"),
                Segment(id="s3", block_id="b1", text="Terms and definitions."),
            ],
            "en_to_zh",
            [],
        )

        self.assertEqual(client.batch_ids, [["s0"], ["s1", "s2"], ["s3"]])

    def test_http_translator_includes_neighboring_context_without_changing_targets(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment
        from translator_app.translator.base import HttpTranslator

        class FakeHttpClient:
            def __init__(self):
                self.payloads = []

            def post(self, url, headers, json, timeout):
                import json as json_module

                self.payloads.append(json_module.loads(json["messages"][1]["content"]))
                return {
                    "choices": [
                        {
                            "message": {
                                "content": '[{"id":"s2","translation":"translated s2"}]'
                            }
                        }
                    ]
                }

        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="sk-secret",
            model="Qwen3.5-A17B",
            protocol="openai_compatible",
        )
        translator = HttpTranslator(provider, http_client=FakeHttpClient(), timeout=10, batch_size=1)

        results = translator.translate_segments(
            [
                Segment(id="s1", block_id="b1", text="For the supply of"),
                Segment(id="s2", block_id="b1", text="equipment and services"),
                Segment(id="s3", block_id="b1", text="for the project"),
            ],
            "en_to_zh",
            [],
        )

        payload = translator.http_client.payloads[1]
        self.assertEqual(payload["segments"], [{"id": "s2", "text": "equipment and services"}])
        self.assertEqual([item["id"] for item in payload["context"]], ["s1", "s3"])
        self.assertEqual(results[1].text, "translated s2")

    def test_http_translator_records_prompt_terms_from_actual_batch_requests(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment, TermHit
        from translator_app.translator.base import HttpTranslator

        class FakeHttpClient:
            def post(self, url, headers, json, timeout):
                import json as json_module

                payload = json_module.loads(json["messages"][1]["content"])
                rows = [
                    {"id": segment["id"], "translation": f"translated {segment['id']}"}
                    for segment in payload["segments"]
                ]
                return {"choices": [{"message": {"content": json_module.dumps(rows)}}]}

        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="sk-secret",
            model="Qwen3.5-A17B",
            protocol="openai_compatible",
        )
        translator = HttpTranslator(provider, http_client=FakeHttpClient(), timeout=10, batch_size=1)

        translator.translate_segments(
            [
                Segment(id="s1", block_id="b1", text="合同价格"),
                Segment(id="s2", block_id="b2", text="交货日期"),
            ],
            "zh_to_en",
            [
                TermHit("s1", "合同价格", "Contract Price", 0, 4, "zh_to_en", glossary_rows=[2]),
                TermHit("s2", "交货日期", "Delivery Date", 0, 4, "zh_to_en", glossary_rows=[3]),
            ],
        )

        self.assertEqual([item["segment_id"] for item in translator.prompt_terms], ["s1", "s2"])
        self.assertEqual(translator.prompt_terms[0]["request_id"], "translate-00001")
        self.assertEqual(translator.prompt_terms[0]["glossary_rows"], [2])

    def test_http_translator_correct_terms_calls_correction_endpoint(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment, TermHit, TranslationResult
        from translator_app.translator.base import HttpTranslator

        class FakeHttpClient:
            def __init__(self):
                self.payloads = []

            def post(self, url, headers, json, timeout):
                self.payloads.append(json)
                content = json["messages"][1]["content"]
                if '"mode": "correction"' in content:
                    return {
                        "choices": [
                            {
                                "message": {
                                    "content": '[{"id":"s1","translation":"Contract Price"}]'
                                }
                            }
                        ]
                    }
                if len(self.payloads) == 1:
                    return {
                        "choices": [
                            {
                                "message": {
                                    "content": '[{"id":"s1","translation":"Price"}]'
                                }
                            }
                        ]
                    }
                return {"choices": [{"message": {"content": '[{"id":"s1","translation":"Price"}]'}}]}

        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="sk-secret",
            model="Qwen3.5-397B-A17B",
            protocol="openai_compatible",
        )
        fake_client = FakeHttpClient()
        translator = HttpTranslator(provider, http_client=fake_client, timeout=10)

        corrected = translator.correct_terms(
            [TranslationResult(segment_id="s1", text="Price", provider="qwen", model="Qwen3.5-397B-A17B")],
            [TermHit(segment_id="s1", source="合同价格", target="Contract Price", start=0, end=4, direction="zh_to_en")],
            "zh_to_en",
        )

        self.assertEqual(len(fake_client.payloads), 1)
        self.assertIn('"mode": "correction"', fake_client.payloads[0]["messages"][1]["content"])
        self.assertEqual(corrected[0].text, "Contract Price")

    def test_http_translator_uses_translation_cache_before_http_call(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment, TranslationResult
        from translator_app.prompt import PROMPT_VERSION
        from translator_app.translation_cache import TranslationCache, translation_cache_key
        from translator_app.translator.base import HttpTranslator

        class FakeHttpClient:
            def __init__(self):
                self.calls = 0

            def post(self, url, headers, json, timeout):
                self.calls += 1
                raise AssertionError("HTTP should not be called for cache hit")

        with tempfile.TemporaryDirectory() as tmp:
            segment = Segment(id="s1", block_id="b1", text="合同价格")
            cache = TranslationCache(Path(tmp))
            key = translation_cache_key(segment, "zh_to_en", [], PROMPT_VERSION, "Qwen3.5-397B-A17B")
            cache.write(
                key,
                TranslationResult(
                    segment_id="s1",
                    text="Contract Price",
                    provider="qwen",
                    model="Qwen3.5-397B-A17B",
                ),
            )
            client = FakeHttpClient()
            provider = ProviderConfig(
                name="qwen",
                base_url="http://192.168.48.114:4000/v1/chat/completions",
                api_key="sk-secret",
                model="Qwen3.5-397B-A17B",
                protocol="openai_compatible",
            )
            translator = HttpTranslator(provider, http_client=client, timeout=10, cache_dir=Path(tmp))

            results = translator.translate_segments([segment], "zh_to_en", [])

            self.assertEqual(results[0].text, "Contract Price")
            self.assertEqual(client.calls, 0)

    def test_http_translator_retries_transient_batch_failure(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment
        from translator_app.translator.base import HttpTranslator

        class FakeHttpClient:
            def __init__(self):
                self.calls = 0

            def post(self, url, headers, json, timeout):
                self.calls += 1
                if self.calls == 1:
                    raise RuntimeError("temporary timeout")
                return {"choices": [{"message": {"content": '[{"id":"s1","translation":"Contract Price"}]'}}]}

        client = FakeHttpClient()
        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="sk-secret",
            model="Qwen3.5-397B-A17B",
            protocol="openai_compatible",
        )
        translator = HttpTranslator(provider, http_client=client, timeout=10, max_retries=2, retry_backoff=0)

        results = translator.translate_segments(
            [Segment(id="s1", block_id="b1", text="合同价格")],
            "zh_to_en",
            [],
        )

        self.assertEqual(results[0].text, "Contract Price")
        self.assertEqual(client.calls, 2)

    def test_http_translator_limits_parallel_batch_requests_by_max_concurrency(self):
        from translator_app.config import ProviderConfig
        from translator_app.models import Segment
        from translator_app.translator.base import HttpTranslator

        class FakeHttpClient:
            def __init__(self):
                self.active = 0
                self.max_active = 0
                self.lock = threading.Lock()

            def post(self, url, headers, json, timeout):
                import json as json_module

                with self.lock:
                    self.active += 1
                    self.max_active = max(self.max_active, self.active)
                time.sleep(0.05)
                payload = json_module.loads(json["messages"][1]["content"])
                rows = [
                    {"id": segment["id"], "translation": f"translated {segment['id']}"}
                    for segment in payload["segments"]
                ]
                with self.lock:
                    self.active -= 1
                return {"choices": [{"message": {"content": json_module.dumps(rows)}}]}

        client = FakeHttpClient()
        provider = ProviderConfig(
            name="qwen",
            base_url="http://192.168.48.114:4000/v1/chat/completions",
            api_key="sk-secret",
            model="Qwen3.5-397B-A17B",
            protocol="openai_compatible",
        )
        translator = HttpTranslator(
            provider,
            http_client=client,
            timeout=10,
            batch_size=1,
            max_concurrency=2,
        )

        results = translator.translate_segments(
            [Segment(id=f"s{index}", block_id=f"b{index}", text=f"文本{index}") for index in range(4)],
            "zh_to_en",
            [],
        )

        self.assertEqual(client.max_active, 2)
        self.assertEqual([item.text for item in results], [
            "translated s0",
            "translated s1",
            "translated s2",
            "translated s3",
        ])


if __name__ == "__main__":
    unittest.main()
