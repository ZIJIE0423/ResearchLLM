"""Strict API input models. Secrets are deliberately absent from run configuration."""
from __future__ import annotations

from datetime import date
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TICKERS = ("NVDA", "MSFT")
MODULES = (
    "macro_analysis", "industry_analysis", "fundamental_analysis", "financial_statement_analysis",
    "growth_and_profitability_analysis", "cash_flow_analysis", "solvency_analysis", "valuation_analysis",
    "market_and_risk_analysis", "peer_comparison", "cross_company_factor_analysis", "earnings_call_analysis",
    "management_guidance", "scenario_analysis", "evidence_review",
)
METRICS = {
    "revenue", "revenue_growth", "gross_profit", "gross_margin", "operating_income",
    "operating_margin", "net_income", "net_margin", "eps", "ocf", "capex", "fcf",
    "fcf_margin", "fcf_yoy", "capex_intensity", "cash_conversion", "roe", "roa",
    "current_ratio", "debt_equity", "receivables_growth_since_fy", "inventory_growth_since_fy",
    "approx_ttm_eps", "approx_trailing_pe", "ttm_fcf_yield", "pb", "pe", "close",
    "total_return", "annual_volatility", "max_drawdown", "var95", "cvar95", "sharpe",
    "current_fy_consensus_multiple", "next_fy_consensus_multiple",
}
DATA_SOURCES = {"sec_edgar", "yahoo_finance", "corporate_ir", "seeking_alpha", "transcripts", "datasinking", "uploads"}
REPORT_FORMATS = {"md", "pdf", "json"}


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ResearchConfig(ApiModel):
    tickers: list[str] = Field(min_length=1, max_length=2)
    as_of: date
    snapshot_only: bool = False
    annual_years: int = Field(default=3, ge=1, le=10)
    quarter_limit: int = Field(default=8, ge=1, le=20)
    history_days: int = Field(default=365, ge=30, le=3650)
    document_window_days: int = Field(default=1095, ge=1, le=3650)
    modules: list[str] = Field(default_factory=lambda: list(MODULES), max_length=len(MODULES))
    metrics: list[str] = Field(default_factory=list, max_length=len(METRICS))
    custom_instructions: str = Field(default="", max_length=10000)
    preset: Literal["quick", "standard", "deep"] | None = None
    benchmark: str | None = Field(default="SPY", max_length=20)
    peer: str | None = Field(default=None, max_length=10)
    report_language: Literal["en", "en-US"] = "en"
    report_length: Literal["short", "standard", "long"] = "standard"
    report_formats: list[str] = Field(default_factory=lambda: ["md", "pdf", "json"], min_length=1, max_length=3)
    data_sources: list[str] = Field(default_factory=lambda: sorted(DATA_SOURCES), max_length=len(DATA_SOURCES))

    @field_validator("tickers")
    @classmethod
    def valid_tickers(cls, value: list[str]) -> list[str]:
        value = [v.upper() for v in value]
        if len(set(value)) != len(value) or any(v not in TICKERS for v in value):
            raise ValueError("tickers must contain unique NVDA/MSFT values")
        return value

    @field_validator("as_of")
    @classmethod
    def not_future(cls, value: date) -> date:
        if value > date.today():
            raise ValueError("as_of cannot be in the future")
        return value

    @field_validator("modules")
    @classmethod
    def valid_modules(cls, value: list[str]) -> list[str]:
        if not value or len(set(value)) != len(value) or any(v not in MODULES for v in value):
            raise ValueError("modules contain unknown or duplicate values")
        return value

    @field_validator("metrics")
    @classmethod
    def valid_metrics(cls, value: list[str]) -> list[str]:
        normalized = [v.rsplit(".", 1)[-1] for v in value]
        if len(set(normalized)) != len(normalized) or any(v not in METRICS for v in normalized):
            raise ValueError("metrics contain unsupported or duplicate values")
        return normalized

    @field_validator("benchmark")
    @classmethod
    def valid_benchmark(cls, value: str | None) -> str | None:
        if value is not None and value.upper() != "SPY":
            raise ValueError("only SPY benchmark is supported")
        return value.upper() if value else None

    @field_validator("peer")
    @classmethod
    def valid_peer(cls, value: str | None) -> str | None:
        if value is not None and value.upper() not in TICKERS:
            raise ValueError("peer must be NVDA or MSFT")
        return value.upper() if value else None

    @field_validator("report_formats")
    @classmethod
    def valid_formats(cls, value: list[str]) -> list[str]:
        value = [v.lower() for v in value]
        if len(set(value)) != len(value) or any(v not in REPORT_FORMATS for v in value):
            raise ValueError("report_formats must be unique md/pdf/json values")
        return value

    @field_validator("data_sources")
    @classmethod
    def valid_sources(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value) or any(v not in DATA_SOURCES for v in value):
            raise ValueError("data_sources contain unknown or duplicate values")
        return value


class ResearchRequest(ApiModel):
    config: ResearchConfig


class VersionRequest(ApiModel):
    overrides: dict = Field(default_factory=dict)


class LLMSettingsInput(ApiModel):
    api_key: str | None = Field(default=None, max_length=500)
    base_url: str = "https://api.deepseek.com"
    model: str = Field(default="deepseek-flash", min_length=1, max_length=100)
    clear_api_key: bool = False

    @field_validator("base_url")
    @classmethod
    def secure_base_url(cls, value: str) -> str:
        try:
            parsed = urlsplit(value)
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                    or parsed.password is not None or parsed.query or parsed.fragment):
                raise ValueError
            # Accessing port also validates malformed/out-of-range ports.
            parsed.port
        except (ValueError, UnicodeError):
            raise ValueError("base_url must be HTTPS without userinfo, query, or fragment") from None
        return value.rstrip("/")

    @model_validator(mode="after")
    def key_operation(self):
        if self.clear_api_key and self.api_key is not None:
            raise ValueError("api_key and clear_api_key are mutually exclusive")
        if self.api_key is not None and not self.api_key.strip():
            raise ValueError("api_key cannot be blank; use clear_api_key")
        return self


class CopilotMessageInput(ApiModel):
    session_id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    message: str = Field(min_length=1, max_length=20000)


class TemplateInput(ApiModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    config: ResearchConfig


class ScheduleInput(ApiModel):
    name: str = Field(min_length=1, max_length=120)
    config: ResearchConfig
    frequency: Literal["daily", "weekly", "monthly", "custom"]
    time: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    timezone: str = Field(default="UTC", min_length=1, max_length=100)
    interval_days: int | None = Field(default=None, ge=1, le=365)
    weekday: int | None = Field(default=None, ge=0, le=6)
    day_of_month: int | None = Field(default=None, ge=1, le=31)
    start_date: date | None = None
    enabled: bool = True

    @model_validator(mode="after")
    def frequency_fields(self):
        from zoneinfo import ZoneInfo
        try:
            ZoneInfo(self.timezone)
        except Exception:
            raise ValueError("timezone must be a valid IANA timezone") from None
        if self.frequency == "custom" and self.interval_days is None:
            raise ValueError("custom frequency requires interval_days")
        if self.frequency == "weekly" and self.weekday is None:
            raise ValueError("weekly frequency requires weekday (Monday=0)")
        if self.frequency == "monthly" and self.day_of_month is None:
            raise ValueError("monthly frequency requires day_of_month")
        return self


class CustomSourceURL(ApiModel):
    """Metadata required by V4's official collector; publication dates are never invented."""
    url: str = Field(max_length=2048)
    ticker: Literal["NVDA", "MSFT"]
    published_at: date
    title: str = Field(min_length=1, max_length=300)
    period_end: date | None = None

    @field_validator("url")
    @classmethod
    def official_url(cls, value: str) -> str:
        validate_official_url(value)
        return value

    @model_validator(mode="after")
    def valid_dates(self):
        if self.published_at > date.today() or self.period_end and self.period_end > self.published_at:
            raise ValueError("custom source dates cannot be future and period_end cannot follow publication")
        return self


class DataSourceUpdate(ApiModel):
    enabled: bool
    cache_fallback: bool
    priority: int = Field(default=100, ge=0, le=100)
    official_url: str | None = Field(default=None, max_length=2048)
    ticker: Literal["NVDA", "MSFT"] | None = None
    title: str | None = Field(default=None, max_length=300)
    published_at: date | None = None
    period_end: date | None = None

    @model_validator(mode="after")
    def valid_official_metadata(self):
        if self.official_url:
            validate_official_url(self.official_url)
            if not self.ticker or not self.title or not self.published_at:
                raise ValueError("custom official URL requires ticker, title and published_at")
            if self.published_at > date.today() or self.period_end and self.period_end > self.published_at:
                raise ValueError("custom source dates cannot be future and period_end cannot follow publication")
        return self


class DataSourceSettings(ApiModel):
    enabled: dict[str, bool] = Field(default_factory=lambda: {k: True for k in DATA_SOURCES})
    priority: dict[str, int] = Field(default_factory=lambda: {k: i for i, k in enumerate(sorted(DATA_SOURCES))})
    cache_fallback: dict[str, bool] = Field(default_factory=lambda: {k: True for k in DATA_SOURCES})
    custom_urls: list[CustomSourceURL] = Field(default_factory=list, max_length=100)
    # Known read-only catalog fields may round-trip through GET -> PUT; never persist them.
    data_sources: list[dict] = Field(default_factory=list, exclude=True)
    settings: dict | None = Field(default=None, exclude=True)

    @field_validator("enabled", "cache_fallback")
    @classmethod
    def valid_flags(cls, value: dict[str, bool]) -> dict[str, bool]:
        if any(k not in DATA_SOURCES for k in value):
            raise ValueError("unknown data source")
        return value

    @field_validator("priority")
    @classmethod
    def valid_priority(cls, value: dict[str, int]) -> dict[str, int]:
        if any(k not in DATA_SOURCES or not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 100 for k, v in value.items()):
            raise ValueError("priority must map known sources to integers 0..100")
        return value

    @field_validator("custom_urls")
    @classmethod
    def valid_custom_urls(cls, value: list[CustomSourceURL]) -> list[CustomSourceURL]:
        if len({item.url for item in value}) != len(value):
            raise ValueError("custom_urls cannot contain duplicates")
        return value


OFFICIAL_DOMAINS = (
    "investor.nvidia.com", "www.microsoft.com", "news.microsoft.com",
)


def validate_official_url(value: str) -> None:
    """Allow explicit official domains only; this is not a general URL fetcher."""
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").rstrip(".").lower()
        if (parsed.scheme != "https" or not host or parsed.username is not None
                or parsed.password is not None or parsed.fragment or len(value) > 2048):
            raise ValueError
        parsed.port
        if host not in OFFICIAL_DOMAINS:
            raise ValueError
    except (ValueError, UnicodeError):
        raise ValueError("custom URL must be HTTPS on investor.nvidia.com, www.microsoft.com, or news.microsoft.com") from None
