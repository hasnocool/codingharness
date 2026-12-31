"""Validated application settings. Filename: config.py."""

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-backed settings for the Evolve service."""

    model_config = SettingsConfigDict(
        env_prefix="EVOLVE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Project Evolve"
    environment: str = "development"
    host: str = "127.0.0.1"
    port: int = 8000
    log_level: str = "INFO"
    database_url: SecretStr = SecretStr("postgresql+asyncpg://evolve:evolve@127.0.0.1:5432/evolve")
    database_echo: bool = False
    database_connect_timeout_seconds: float = 5.0

    # --- Hosted free-tier model access (zero-cost by default) ---
    # Paid or pricing-unverified models are rejected before any request is
    # sent unless this explicit override is set. Setting it logs a warning
    # for every non-free request (see evolve.providers.policy).
    model_allow_paid_models: bool = False
    model_request_timeout_seconds: float = Field(default=60.0, gt=0)
    model_cooldown_seconds: float = Field(default=60.0, ge=0)
    model_max_fallback_attempts: int = Field(default=3, ge=1)
    model_max_concurrent_requests: int = Field(default=4, ge=1)
    # Cap model output tokens so a free-tier repetition loop cannot run
    # for many minutes; 0 means provider default.
    model_max_output_tokens: int = Field(default=8192, ge=0)
    # Ordered "provider:model_id" preferences, e.g.
    # EVOLVE_MODEL_PREFERENCES='["groq:llama-3.3-70b-versatile"]' (JSON list).
    # Empty means: use the curated free catalog order for configured providers.
    model_preferences: list[str] = Field(default_factory=list)
    # Quota-backed providers only. Models from any other provider are
    # blocked by policy even if curated free (and even with the paid
    # override). Empty list disables the restriction (all providers).
    # Env format: EVOLVE_MODEL_ALLOWED_PROVIDERS='["openrouter","nvidia"]'
    model_allowed_providers: list[str] = Field(default_factory=lambda: ["openrouter", "nvidia"])
    # When set, the app router traces model messages to
    # <trace_directory>/app.trace.jsonl (bench runs use their own files).
    trace_directory: str | None = None

    # Singular keys (back-compat) plus plural lists per provider. Plural
    # env values are JSON lists, e.g. EVOLVE_NVIDIA_API_KEYS='["k1","k2"]'.
    # The gateway rotates across all configured keys per provider and
    # cools down a key after 429/auth failures.
    groq_api_key: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    cerebras_api_key: SecretStr | None = None

    groq_api_keys: list[SecretStr] = Field(default_factory=list)
    openrouter_api_keys: list[SecretStr] = Field(default_factory=list)
    gemini_api_keys: list[SecretStr] = Field(default_factory=list)
    cerebras_api_keys: list[SecretStr] = Field(default_factory=list)
    nvidia_api_keys: list[SecretStr] = Field(default_factory=list)
    huggingface_api_keys: list[SecretStr] = Field(default_factory=list)
    zai_api_keys: list[SecretStr] = Field(default_factory=list)
    llm7_api_keys: list[SecretStr] = Field(default_factory=list)
    agnes_api_keys: list[SecretStr] = Field(default_factory=list)
    deepseek_api_keys: list[SecretStr] = Field(default_factory=list)
    opencode_api_keys: list[SecretStr] = Field(default_factory=list)

    def provider_api_keys(self, provider_id: str) -> tuple[SecretStr, ...]:
        """Return all configured keys for a provider, blanks/dupes removed."""
        singles: dict[str, SecretStr | None] = {
            "groq": self.groq_api_key,
            "openrouter": self.openrouter_api_key,
            "gemini": self.gemini_api_key,
            "cerebras": self.cerebras_api_key,
        }
        plurals: dict[str, list[SecretStr]] = {
            "groq": self.groq_api_keys,
            "openrouter": self.openrouter_api_keys,
            "gemini": self.gemini_api_keys,
            "cerebras": self.cerebras_api_keys,
            "nvidia": self.nvidia_api_keys,
            "huggingface": self.huggingface_api_keys,
            "zai": self.zai_api_keys,
            "llm7": self.llm7_api_keys,
            "agnes": self.agnes_api_keys,
            "deepseek": self.deepseek_api_keys,
            "opencode": self.opencode_api_keys,
        }
        ordered = [singles.get(provider_id), *plurals.get(provider_id, [])]
        seen: set[str] = set()
        keys: list[SecretStr] = []
        for key in ordered:
            if key is None:
                continue
            value = key.get_secret_value().strip()
            if value and value not in seen:
                seen.add(value)
                keys.append(key)
        return tuple(keys)

    def provider_api_key(self, provider_id: str) -> SecretStr | None:
        """Return the first configured key for a provider, if any."""
        keys = self.provider_api_keys(provider_id)
        return keys[0] if keys else None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings instance."""
    return Settings()
