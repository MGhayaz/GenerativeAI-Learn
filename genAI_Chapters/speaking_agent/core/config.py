
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):

    # ============================================================
    # SECRETS / API KEYS
    # ============================================================

    google_api_key: SecretStr | None = None
    gemini_keys: list[SecretStr] = Field(default_factory=list)
    tavily_api_key: SecretStr | None = None

    # ============================================================
    # SEARCH CONFIGURATION
    # ============================================================
    search_provider: Literal["tavily"] = "tavily"
    search_timeout_seconds: float = Field(default=8.0, ge=1.0)
    search_max_results: int = Field(default=5, ge=1, le=10)

    # ============================================================
    # LLM CONFIGURATION
    # ============================================================

    # Model
    model_name: str = "gemini-3.5-flash-lite"
    model_temperature: float = 0
    gemini_api_version: str = "v1beta"

    # LLM timeouts and retries
    gemini_timeout_ms: int = Field(default=60_000, ge=10_000)
    llm_max_transport_retries: int = Field(default=1, ge=0)
    retryable_status_codes: frozenset[int] = frozenset(
        {429, 500, 502, 503, 504}
    )

    llm_max_retries: int = 3
    llm_retry_base_delay: float = 1.0
    llm_retry_max_delay: float = 8.0

    # Intent classifier
    intent_model_name: str | None = None  # None = same as model_name
    intent_timeout_ms: int = Field(default=12_000, ge=1_000)
    intent_max_attempts: int = Field(default=2, ge=1, le=3)
    intent_max_remaining_chars: int = Field(default=500, ge=50)


    # ============================================================
    # CONTEXT WINDOW CONFIGURATION
    # ============================================================

    input_budget_tokens: int = Field(default=16000, ge=2000)
    history_low_ratio: float = Field(default=0.6, ge=0.3, le=0.9)
    keep_full_turns: int = Field(default=2, ge=0)
    min_recent_turns: int = Field(default=2, ge=1)
    old_output_max_chars: int = Field(default=300, ge=50)
    chars_per_token: float = Field(default=3.5, gt=0)

    # Update this value by running scripts.llm-smoke to measure
    # new constant config DB schema values like prompt tokens and
    # fixed overhead.
    #
    # Whenever the system prompt or tool schemas change, measure
    # again. Otherwise prediction error may increase from ~0.7%
    # to ~3% in MongoDB documents on each turn.
    fixed_overhead_default: int = 2158
    # 1938 old ; changed on 25 in order to add websearch prompt
    # 1900 Old; changed on 25 dec after adding instructions so that model pronounces file and folder names exactly as they are without reading out long paths or code unless the user asks.
    # 1410 Old; changed on 24 December after fixing multi tool calling and iterative tool calling bottleneck and re-implementing the forbidden securityfeatures of project.
    # 1288: Old; changed on 23 December after adding EndSessionArg tool.
    # 1285: Old; changed after function argument omission section.
    # 1347: Old; changed after execute command function changes.
    # 4238: Old; changed on 20 December for shell command safety.
    # 3636: Old; changed on 19 December.
    # 3963: Old; changed on 16 December.
    # 3850: Old; changed on 26 November.


    # ============================================================
    # TOOLS / WORKSPACE CONFIGURATION
    # ============================================================

    working_directory: Path

    max_tool_iterations: int = Field(
        default=5,
        ge=1,
        le=20,
    )

    max_tool_output_chars: int = Field(
        default=4000,
        ge=200,
        le=50000,
    )

    max_write_chars: int = Field(default=200_000, ge=1_000)
    action_preview_chars: int = Field(default=300, ge=50)

    weather_timeout_seconds: float = Field(default=10.0, ge=1.0)

    # Ye property ek hi jagah decide karti hai ki search hai ya nahi: key na ho ya switch off ho toh tool aur prompt dono se gayab.
    web_search_enabled: bool = True
    unstored_result_tools: frozenset[str] = frozenset({"web_search"})

    @property
    def web_search_available(self) -> bool:
        return self.web_search_enabled and bool(self.tavily_api_key)


    # ============================================================
    # SPEECH CONFIGURATION
    # ============================================================

    # STT (Speech-to-Text)
    stt_timeout_seconds: float = Field(default=15.0, ge=3.0)

    max_phrase_seconds: int = Field(default=60, ge=5)

    mic_calibration_seconds: float = Field(default=1.0, gt=0)
    mic_pause_threshold: float = Field(default=2.0, gt=0)

    # TTS (Text-to-Speech)
    tts_model: str = "gemini-3.1-flash-tts-preview"
    voice_name: str = "Leda"


    # ============================================================
    # CONVERSATION CONFIGURATION
    # ============================================================

    chat_closure_set: set[str] = {
        "exit",
        "band hojao",
        "bye",
    }


    # ============================================================
    # PERSISTENCE CONFIGURATION
    # ============================================================

    mongodb_connection_id: str = Field(
        ...,
        min_length=1,
    )

    mongodb_connection_password: SecretStr = Field(
        ...,
        min_length=1,
    )

    mongodb_host: str = "speaking-agent-cluster.gb3iwdu.mongodb.net"
    mongodb_database_name: str = "speaking_agent_conversation_logs"
    mongodb_cooldown_seconds: int = Field(default=60, ge=1)

    # mongodb_regular_collection_name: str = "regular conversations"
    mongodb_turns_collection_name: str = "turns"

    mongodb_timeout_ms: int = Field(default=5_000, ge=1_000)

    resume_turn_limit: int = Field(default=50, ge=1)


    # ============================================================
    # LOGGING CONFIGURATION
    # ============================================================

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"


    # ============================================================
    # PYDANTIC SETTINGS
    # ============================================================

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_gemini_keys(self) -> "Settings":
        keys = self.gemini_keys or (
            [self.google_api_key] if self.google_api_key else []
        )

        keys = [
            key
            for key in keys
            if key.get_secret_value().strip()
        ]

        if not keys:
            raise ValueError(
                "Set GEMINI_KEYS or GOOGLE_API_KEY in .env"
            )

        self.gemini_keys = keys
        return self


settings = Settings()
