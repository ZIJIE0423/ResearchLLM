"""LLM configuration isolation and secret redaction helpers."""
from __future__ import annotations

import inspect
import os
import re
from pathlib import Path
from typing import Any
from dotenv import load_dotenv

from .db import Database

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
DEFAULT_LLM = {"base_url": os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
               "model": os.getenv("DEEPSEEK_MODEL", "deepseek-flash"), "api_key": os.getenv("DEEPSEEK_API_KEY") or None}
SENSITIVE_KEYS = {"api_key", "apikey", "deepseek_api_key", "authorization", "token", "secret", "password", "cookie", "set-cookie"}


def llm_settings(db: Database) -> dict:
    stored = db.get_setting("llm", {})
    return {**DEFAULT_LLM, **{k: stored.get(k, DEFAULT_LLM[k]) for k in DEFAULT_LLM}}


def public_llm_settings(db: Database) -> dict:
    settings = llm_settings(db)
    return {"key_configured": bool(settings.get("api_key")), "base_url": settings["base_url"], "model": settings["model"]}


def build_client(settings: dict):
    """Use the injectable V4 client; never fall back to process-global secret mutation in API threads."""
    if not settings.get("api_key"):
        raise ValueError("DeepSeek API key is not configured")
    from agent.research_agent import DeepSeekClient
    parameters = inspect.signature(DeepSeekClient).parameters
    if not {"api_key", "base_url", "model"}.issubset(parameters):
        raise RuntimeError("Installed DeepSeekClient does not yet support injected Workspace settings")
    return DeepSeekClient(api_key=settings["api_key"], base_url=settings["base_url"], model=settings["model"])


def redact(value: Any, secrets: list[str] | None = None) -> Any:
    """Recursively remove sensitive fields and known key values before persistence or display."""
    secrets = [s for s in (secrets or []) if s]
    if isinstance(value, dict):
        return {str(k): ("[redacted]" if str(k).lower() in SENSITIVE_KEYS else redact(v, secrets)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v, secrets) for v in value]
    if isinstance(value, str):
        text = value
        for secret in secrets:
            text = text.replace(secret, "[redacted]")
        text = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+", r"\1[redacted]", text)
        text = re.sub(r"(?i)(api[_-]?key\s*[=:]\s*)\S+", r"\1[redacted]", text)
        return text[:10000]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)[:10000]
