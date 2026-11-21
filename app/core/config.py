from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    APP_NAME: str = "FMPMS"
    ENVIRONMENT: str = "development"

    DATABASE_URL: str
    SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 720
    CORS_ORIGINS: str = "http://localhost:5173"

    COMPANY_NAME: str = "FM Medical Systems Pvt. Ltd."
    COMPANY_EMAIL: str = "orders@fmmedical.example.com"
    COMPANY_PHONE: str = "+91 11 4000 1234"
    COMPANY_GSTIN: str = "07AABCF1234M1Z5"
    COMPANY_ADDRESS: str = "Plot 21, Okhla Industrial Area Phase II, New Delhi 110020"

    DEFAULT_PAYMENT_TERMS_DAYS: int = 15
    UPLOAD_DIR: str = "uploads"

    # Outgoing mail. Emails are only queued in the notifications table today,
    # see docs/BACKEND_TASKS.md (F6) for the SMTP delivery task.
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_USE_TLS: bool = True
    SMTP_FROM: str | None = None

    @property
    def sqlalchemy_database_url(self) -> str:
        url = self.DATABASE_URL
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def upload_path(self) -> Path:
        path = Path(self.UPLOAD_DIR)
        return path if path.is_absolute() else BACKEND_DIR / path


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
