from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CHL_", env_file=".env", extra="ignore", populate_by_name=True)
    data_dir: Path = Path("data")
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    openai_api_key: SecretStr | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    ai_model: str = ""
    ai_timeout_seconds: float = Field(default=20, ge=1, le=120)
    ai_max_retries: int = Field(default=1, ge=0, le=2)
    # High personal-use caps: enough headroom for normal play while retaining
    # a ceiling against runaway loops or accidental repeated requests.
    ai_daily_call_limit: int = Field(default=1000, ge=1, le=10000)
    ai_daily_token_budget: int = Field(default=10000000, ge=1000, le=100000000)
    ai_max_output_tokens: int = Field(default=1200, ge=100, le=2000)
    chatgpt_runtime_url: str = "http://127.0.0.1:8765"
    chatgpt_runtime_key: SecretStr | None = None

    @property
    def database_url(self) -> str:
        return "sqlite:///" + (self.data_dir.resolve() / "league.sqlite3").as_posix()
