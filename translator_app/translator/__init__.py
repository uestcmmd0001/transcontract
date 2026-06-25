from .base import BaseTranslator, HttpTranslator, MockTranslator


def create_translator(provider: str, config=None):
    if provider == "mock":
        return MockTranslator()
    if provider in {"qwen", "openai", "claudecode"}:
        if config is None:
            from translator_app.config import load_config

            config = load_config()
        return HttpTranslator(
            config.providers[provider],
            timeout=config.llm_timeout,
            batch_size=config.llm_batch_size,
            cache_dir=config.cache_dir,
            max_concurrency=config.llm_max_concurrency,
        )
    raise ValueError(f"unsupported provider: {provider}")


__all__ = ["BaseTranslator", "MockTranslator", "HttpTranslator", "create_translator"]
