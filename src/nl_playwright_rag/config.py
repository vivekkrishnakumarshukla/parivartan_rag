from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    deepseek_api_key: str
    deepseek_base_url: str
    deepseek_model: str
    deepseek_temperature: float
    deepseek_max_tokens: int
    openai_api_key: str
    openai_embedding_model: str
    rag_top_k: int
    offline_mode: bool


def load_settings(env_file: str | Path | None = None, offline_override: bool | None = None) -> Settings:
    if env_file:
        load_dotenv(env_file)
    else:
        load_dotenv()

    offline_env = os.getenv("OFFLINE_MODE", "false").strip().lower() in {"1", "true", "yes", "y"}
    offline = offline_override if offline_override is not None else offline_env

    return Settings(
        deepseek_api_key=os.getenv("DEEPSEEK_API_KEY", ""),
        deepseek_base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        deepseek_model=os.getenv("DEEPSEEK_MODEL", "deepseek-v4-pro"),
        deepseek_temperature=float(os.getenv("DEEPSEEK_TEMPERATURE", "0.1")),
        deepseek_max_tokens=int(os.getenv("DEEPSEEK_MAX_TOKENS", "8192")),
        openai_api_key=os.getenv("OPENAI_API_KEY", ""),
        openai_embedding_model=os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"),
        rag_top_k=int(os.getenv("RAG_TOP_K", "8")),
        offline_mode=offline,
    )


class ConfigError(RuntimeError):
    pass


def require_api_keys(settings: Settings, need_chat: bool = True, need_embeddings: bool = True) -> None:
    if settings.offline_mode:
        return
    missing: list[str] = []
    if need_chat and not settings.deepseek_api_key:
        missing.append("DEEPSEEK_API_KEY")
    if need_embeddings and not settings.openai_api_key:
        missing.append("OPENAI_API_KEY")
    if missing:
        raise ConfigError(
            "Missing required environment variable(s): " + ", ".join(missing) +
            ". Create .env from .env.example or run with --offline for a smoke test."
        )
