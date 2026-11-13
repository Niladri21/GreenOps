from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "GreenOps API"
    app_env: str = "development"
    debug: bool = False
    log_level: str = "INFO"
    database_url: str
    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:5173"]
    secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60


@lru_cache
def get_settings() -> Settings:
    return Settings()