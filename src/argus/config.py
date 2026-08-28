"""Central settings.

Everything is environment-driven (ARGUS_ prefix) with working defaults so the
full pipeline runs on a laptop with zero external services. See .env.example.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class BusSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ARGUS_BUS_", env_file=".env", extra="ignore")

    backend: str = "memory"  # "memory" | "kafka"
    kafka_bootstrap: str = "localhost:9092"
    consumer_group: str = "argus"


class StoreSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ARGUS_STORE_", env_file=".env", extra="ignore")

    url: str = "sqlite+aiosqlite:///./data/argus.db"
    echo: bool = False


class LakeSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ARGUS_LAKE_", env_file=".env", extra="ignore")

    url: str = "./data/lake"  # local dir or s3://bucket/prefix


class VectorSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ARGUS_VECTOR_", env_file=".env", extra="ignore")

    backend: str = "local"  # "local" | "qdrant"
    qdrant_url: str = "http://localhost:6333"
    collection: str = "argus_observations"
    near_dup_threshold: float = 0.90


class LLMSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ARGUS_LLM_", env_file=".env", extra="ignore")

    api_key: str = Field(default_factory=lambda: os.environ.get("ANTHROPIC_API_KEY", ""))
    model: str = "claude-sonnet-5"
    max_tokens: int = 1024
    timeout_s: float = 30.0

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)


class VerificationSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ARGUS_VERIFY_", env_file=".env", extra="ignore")

    verify_threshold: float = 0.70
    escalate_threshold: float = 0.55
    min_modalities: int = 2
    trust_alpha: float = Field(default=0.10, ge=0.0, le=1.0)
    trust_default: float = Field(default=0.65, ge=0.0, le=1.0)
    critic_penalty: float = 0.60  # multiplier applied per contradiction
    pending_ttl_minutes: int = 120  # single-modality claims expire after this
    contradiction_window_minutes: int = 60
    merge_radius_km: float = 12.0  # observations attach to claims within this radius


class IngestSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ARGUS_INGEST_", env_file=".env", extra="ignore")

    interval_seconds: float = 60.0
    live_sources: str = ""  # allowlist of connector names for live mode; empty = all configured
    mastodon_hashtags: str = "earthquake,wildfire,flood"
    mastodon_instances: str = "mastodon.social,mas.to"  # tried in order; 429 falls through
    mastodon_rss_url: str = ""  # optional RSS bridge template ({tag}), last resort after 429s
    news_feeds: str = (
        "https://feeds.bbci.co.uk/world/rss.xml,https://www.aljazeera.com/xml/rss/all.xml"
    )
    firms_map_key: str = Field(default_factory=lambda: os.environ.get("NASA_FIRMS_MAP_KEY", ""))
    firms_area: str = "-10,30,40,50"  # west,south,east,north — Mediterranean default
    openweather_api_key: str = Field(
        default_factory=lambda: os.environ.get("OPENWEATHER_API_KEY", "")
    )
    openweather_cities: str = "Marrakesh,Casablanca,Derna,Benghazi"
    http_timeout_s: float = 20.0
    max_retries: int = 3
    breaker_failures: int = 4
    breaker_cooldown_s: float = 120.0

    @property
    def hashtags(self) -> list[str]:
        return [h.strip() for h in self.mastodon_hashtags.split(",") if h.strip()]

    @property
    def live_sources_list(self) -> list[str]:
        return [s.strip() for s in self.live_sources.split(",") if s.strip()]

    @property
    def mastodon_instances_list(self) -> list[str]:
        return [i.strip() for i in self.mastodon_instances.split(",") if i.strip()]

    @property
    def feeds(self) -> list[str]:
        return [f.strip() for f in self.news_feeds.split(",") if f.strip()]

    @property
    def cities(self) -> list[str]:
        return [c.strip() for c in self.openweather_cities.split(",") if c.strip()]


class ApiSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ARGUS_API_", env_file=".env", extra="ignore")

    host: str = "0.0.0.0"
    port: int = 8000
    token: str = Field(default_factory=lambda: os.environ.get("ARGUS_API_TOKEN", ""))
    cors_origins: str = "http://localhost:5173,http://localhost:3000"
    allow_open_writes: bool = False  # explicit opt-in to unauthenticated writes (dev only)
    trusted_proxy_depth: int = 0  # >0: derive client IP from X-Forwarded-For behind N trusted hops
    ws_per_ip: int = 5  # concurrent WebSocket connections allowed per client IP

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


class AlertSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ARGUS_ALERTS_", env_file=".env", extra="ignore")

    webhook_url: str = Field(default_factory=lambda: os.environ.get("ARGUS_ALERT_WEBHOOK_URL", ""))
    slack_webhook_url: str = Field(
        default_factory=lambda: os.environ.get("ARGUS_SLACK_WEBHOOK_URL", "")
    )
    hmac_secret: str = "change-me"
    min_severity: float = 0.5  # only alert on claims at least this severe

    @property
    def hmac_configured(self) -> bool:
        return self.hmac_secret != "change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ARGUS_", env_file=".env", extra="ignore")

    log_level: str = "INFO"
    data_dir: Path = Path("./data")

    bus: BusSettings = Field(default_factory=BusSettings)
    store: StoreSettings = Field(default_factory=StoreSettings)
    lake: LakeSettings = Field(default_factory=LakeSettings)
    vector: VectorSettings = Field(default_factory=VectorSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    verification: VerificationSettings = Field(default_factory=VerificationSettings)
    ingest: IngestSettings = Field(default_factory=IngestSettings)
    api: ApiSettings = Field(default_factory=ApiSettings)
    alerts: AlertSettings = Field(default_factory=AlertSettings)

    @field_validator("data_dir", mode="before")
    @classmethod
    def _ensure_dir(cls, v: object) -> Path:
        p = Path(str(v))
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
