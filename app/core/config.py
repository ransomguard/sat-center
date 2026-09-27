from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional


class Settings(BaseSettings):
    PROJECT_NAME: str = "RansomGuard Security Awareness Training Center"
    ENV: str = "development"
    DEBUG: bool = True
    API_V1_STR: str = "/api/v1"
    SECRET_KEY: str = "change_this_to_a_secure_secret_key_in_production"

    # Database
    DATABASE_URL: str = "sqlite+aiosqlite:///./sat_center.db"

    # Tracking & Beacon
    BASE_URL: str = "http://localhost:8000"
    BEACON_SECRET_TOKEN: str = "rg_ducky_secret_beacon_2026"

    # SMTP (Optional)
    SMTP_HOST: Optional[str] = None
    SMTP_PORT: int = 587
    SMTP_USER: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = None
    SMTP_FROM_NAME: str = "보안인식훈련센터"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()
