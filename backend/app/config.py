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

    # Demo data for testing (see seed.py). Off unless SEED_DEMO=true;
    # docker-compose.yml turns it on by default for the dev stack.
    seed_demo: bool = False
    demo_user_name: str = "demo"
    demo_email: str = "demo@splitmate.test"
    demo_password: str = "demo1234"
    demo_group_name: str = "Demo group"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
