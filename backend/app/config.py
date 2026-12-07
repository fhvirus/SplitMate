"""Settings, read from environment variables or the repo-root .env file."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT_ENV, extra="ignore")

    database_url: str = "postgresql://splitmate:splitmate@localhost:5432/splitmate"
    mongo_url: str = "mongodb://localhost:27017"
    mongo_db: str = "splitmate"
    jwt_secret: str = "dev-only-secret-change-me"
    jwt_expire_minutes: int = 720
    cors_origins: str = "http://localhost:5173"
    activity_log_enabled: bool = True  # tests turn this off
    bcrypt_rounds: int = 12            # tests use 4 (fast, insecure)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
