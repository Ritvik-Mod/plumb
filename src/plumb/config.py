"""Runtime settings, read from environment variables (and a local .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env", override=False)
load_dotenv(override=False)

# List prices (USD per 1M tokens: input, output) used for the cost-per-run report.
# Free-tier usage costs $0; we still report what the same run would cost at list price.
PRICES: dict[str, tuple[float, float]] = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "gemini-flash-lite": (0.10, 0.40),
    "gemini-flash": (0.30, 2.50),
    "gemini-pro": (1.25, 10.00),
}

DEFAULT_MODELS = {
    "gemini": "gemini-flash-lite-latest",
    "anthropic": "claude-opus-5-5",
    "openai": "gpt-oss-120b",
}

PROVIDER_KEYS = {
    "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    "anthropic": ("ANTHROPIC_API_KEY",),
    "openai": ("OPENAI_API_KEY",),
}
OPENAI_COMPAT_PROVIDERS = frozenset({"openai", "openai-compatible", "ollama", "groq", "local"})


def _detect_provider() -> str:
    explicit = os.getenv("PLUMB_PROVIDER")
    if explicit:
        return explicit.strip().lower()
    for name, keys in PROVIDER_KEYS.items():
        if any(os.getenv(k, "").strip() for k in keys):
            return name
    if os.getenv("PLUMB_OPENAI_BASE_URL"):
        return "openai"
    return "gemini"


def price_for(model: str) -> tuple[float, float]:
    if model in PRICES:
        return PRICES[model]
    m = model.lower()
    if "flash-lite" in m:
        return PRICES["gemini-flash-lite"]
    if "flash" in m:
        return PRICES["gemini-flash"]
    if "gemini" in m and "pro" in m:
        return PRICES["gemini-pro"]
    return (0.0, 0.0)


@dataclass
class Settings:
    provider: str = field(default_factory=_detect_provider)
    model: str = ""
    openai_base_url: str | None = field(default_factory=lambda: os.getenv("PLUMB_OPENAI_BASE_URL"))
    rpm: int = field(default_factory=lambda: int(os.getenv("PLUMB_RPM", "0")))
    cache_dir: Path = field(default_factory=lambda: Path(os.getenv("PLUMB_CACHE_DIR", REPO_ROOT / ".plumb_cache")))
    offline: bool = field(default_factory=lambda: os.getenv("PLUMB_OFFLINE", "0") == "1")
    # Recorded model responses shipped with the repo, so the sample packages run without a key.
    replay_dir: Path = field(default_factory=lambda: Path(os.getenv("PLUMB_REPLAY_DIR", REPO_ROOT / "replay")))
    today: date = field(default_factory=lambda: date.fromisoformat(os.getenv("PLUMB_TODAY", date.today().isoformat())))
    # Confidence below this value always routes the item to a person.
    handoff_threshold: float = field(default_factory=lambda: float(os.getenv("PLUMB_HANDOFF_THRESHOLD", "0.70")))
    temperature: float | None = field(default_factory=lambda: float(os.environ["PLUMB_TEMPERATURE"]) if os.getenv("PLUMB_TEMPERATURE") else None)

    def __post_init__(self) -> None:
        provider = "openai" if self.provider in OPENAI_COMPAT_PROVIDERS else self.provider
        if provider not in PROVIDER_KEYS:
            raise ValueError(f"Unknown provider '{self.provider}'. Use gemini, anthropic or openai.")
        if not self.model:
            self.model = os.getenv("PLUMB_MODEL") or DEFAULT_MODELS[provider]
        if self.rpm < 0:
            raise ValueError("PLUMB_RPM must be nonnegative. Use 0 for the provider default.")
        if not self.rpm:
            # Free Gemini Flash-Lite allows ~15 requests/minute; stay just under it.
            self.rpm = 14 if self.provider == "gemini" else 50

    def api_key(self) -> str | None:
        provider = "openai" if self.provider in OPENAI_COMPAT_PROVIDERS else self.provider
        for k in PROVIDER_KEYS[provider]:
            value = os.getenv(k, "").strip()
            if value:
                return value
        return None

    @property
    def live_available(self) -> bool:
        return not self.offline and bool(
            self.api_key() or (self.provider in OPENAI_COMPAT_PROVIDERS and self.openai_base_url)
        )


_settings: Settings | None = None


def settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings(**overrides) -> Settings:
    global _settings
    _settings = Settings(**overrides)
    return _settings
