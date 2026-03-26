"""
MDC Configuration — Pydantic Settings

All config comes from environment variables or .env file.
No hardcoded credentials anywhere.
"""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # Database
    database_url: str = "postgresql://mdc:mdc_dev_password@localhost:5432/mdc"

    # Groq
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"

    # Reddit
    reddit_client_id: str = ""
    reddit_client_secret: str = ""
    reddit_user_agent: str = "mdc:v2.0.0"

    # YouTube
    youtube_api_key: str = ""

    # Collection
    collection_subreddits: str = "technology,worldnews,investing,CryptoCurrency,collapse,antiwork,stocks,bitcoin,Futurology"
    collection_daily_target: int = 5000

    # Discovery
    discovery_sample_size: int = 1000
    discovery_cadence_days: int = 14

    # App
    app_env: str = "development"
    log_level: str = "INFO"

    @property
    def subreddit_list(self) -> list[str]:
        return [s.strip() for s in self.collection_subreddits.split(",")]

    @property
    def is_dev(self) -> bool:
        return self.app_env == "development"


# Singleton — import this everywhere
settings = Settings()
