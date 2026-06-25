from dataclasses import dataclass
import os
from typing import Dict, Mapping, Optional
from urllib.parse import urlparse


DEFAULTS = {
    "LLM_DEFAULT_PROVIDER": "qwen",
    "OPENAI_BASE_URL": "https://ai.lt4net.org/v1",
    "OPENAI_MODEL": "",
    "OPENAI_PROTOCOL": "openai_compatible",
    "CLAUDECODE_BASE_URL": "https://ai.lt4net.org/",
    "CLAUDECODE_MODEL": "",
    "CLAUDECODE_PROTOCOL": "auto",
    "QWEN_BASE_URL": "http://192.168.55.66:8085/v1/chat/completions",
    "QWEN_MODEL": "Qwen3.5-397B-A17B",
    "QWEN_PROTOCOL": "openai_compatible",
    "LLM_TIMEOUT": "120",
    "LLM_MAX_CONCURRENCY": "8",
    "LLM_BATCH_SIZE": "8",
    "SAVE_LLM_RAW_LOGS": "true",
    "MASK_SENSITIVE_LOGS": "false",
    "RUN_RETENTION_DAYS": "30",
    "RUNS_DIR": "runs",
    "CACHE_DIR": "cache",
}


@dataclass
class ProviderConfig:
    name: str
    base_url: str
    api_key: str
    model: str
    protocol: str

    def to_safe_dict(self) -> Dict[str, str]:
        parsed = urlparse(self.base_url)
        host = parsed.netloc or parsed.path
        return {
            "name": self.name,
            "base_url_host": host,
            "model": self.model,
            "protocol": self.protocol,
        }


@dataclass
class AppConfig:
    default_provider: str
    providers: Dict[str, ProviderConfig]
    llm_timeout: int
    llm_max_concurrency: int
    llm_batch_size: int
    save_llm_raw_logs: bool
    mask_sensitive_logs: bool
    run_retention_days: int
    runs_dir: str
    cache_dir: str


def _get(env: Mapping[str, str], key: str) -> str:
    return env.get(key, DEFAULTS.get(key, ""))


def _bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def load_config(env: Optional[Mapping[str, str]] = None) -> AppConfig:
    source = env if env is not None else os.environ
    providers = {
        "openai": ProviderConfig(
            name="openai",
            base_url=_get(source, "OPENAI_BASE_URL"),
            api_key=source.get("OPENAI_API_KEY", ""),
            model=_get(source, "OPENAI_MODEL"),
            protocol=_get(source, "OPENAI_PROTOCOL"),
        ),
        "claudecode": ProviderConfig(
            name="claudecode",
            base_url=_get(source, "CLAUDECODE_BASE_URL"),
            api_key=source.get("CLAUDECODE_API_KEY", ""),
            model=_get(source, "CLAUDECODE_MODEL"),
            protocol=_get(source, "CLAUDECODE_PROTOCOL"),
        ),
        "qwen": ProviderConfig(
            name="qwen",
            base_url=_get(source, "QWEN_BASE_URL"),
            api_key=source.get("QWEN_API_KEY", ""),
            model=_get(source, "QWEN_MODEL"),
            protocol=_get(source, "QWEN_PROTOCOL"),
        ),
    }
    return AppConfig(
        default_provider=_get(source, "LLM_DEFAULT_PROVIDER"),
        providers=providers,
        llm_timeout=int(_get(source, "LLM_TIMEOUT")),
        llm_max_concurrency=int(_get(source, "LLM_MAX_CONCURRENCY")),
        llm_batch_size=int(_get(source, "LLM_BATCH_SIZE")),
        save_llm_raw_logs=_bool(_get(source, "SAVE_LLM_RAW_LOGS")),
        mask_sensitive_logs=_bool(_get(source, "MASK_SENSITIVE_LOGS")),
        run_retention_days=int(_get(source, "RUN_RETENTION_DAYS")),
        runs_dir=_get(source, "RUNS_DIR"),
        cache_dir=_get(source, "CACHE_DIR"),
    )
