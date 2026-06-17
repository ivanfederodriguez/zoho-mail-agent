"""Runtime configuration loaded from .env and environment variables."""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    zoho_inbox_url: str = Field(
        default="https://mail.zoho.com/zm/#mail/folder/inbox",
        validation_alias="ZOHO_INBOX_URL",
    )
    check_interval_minutes: int = Field(default=120, validation_alias="CHECK_INTERVAL_MINUTES")
    headless: bool = Field(default=False, validation_alias="HEADLESS")
    database_path: Path = Field(default=Path("./data/state.sqlite"), validation_alias="DATABASE_PATH")
    browser_profile_dir: Path = Field(default=Path("./browser_profile"), validation_alias="BROWSER_PROFILE_DIR")
    notify_to_email: str = Field(default="mi_email_frecuente@example.com", validation_alias="NOTIFY_TO_EMAIL")
    smtp_host: str = Field(default="", validation_alias="SMTP_HOST")
    smtp_port: int = Field(default=587, validation_alias="SMTP_PORT")
    smtp_username: str = Field(default="", validation_alias="SMTP_USERNAME")
    smtp_password: SecretStr | None = Field(default=None, validation_alias="SMTP_PASSWORD")
    smtp_from_email: str = Field(default="", validation_alias="SMTP_FROM_EMAIL")
    smtp_use_tls: bool = Field(default=True, validation_alias="SMTP_USE_TLS")
    smtp_use_ssl: bool = Field(default=False, validation_alias="SMTP_USE_SSL")
    max_emails_to_check: int = Field(default=20, validation_alias="MAX_EMAILS_TO_CHECK")

    log_dir: Path = Path("./logs")
    debug_dir: Path = Path("./debug")

    @field_validator("check_interval_minutes", "smtp_port", "max_emails_to_check")
    @classmethod
    def positive_int(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("must be greater than 0")
        return value

    def ensure_directories(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.browser_profile_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.debug_dir.mkdir(parents=True, exist_ok=True)

    @property
    def smtp_password_value(self) -> str:
        if self.smtp_password is None:
            return ""
        return self.smtp_password.get_secret_value()

    @property
    def smtp_sender(self) -> str:
        return self.smtp_from_email or self.smtp_username or self.notify_to_email

    @property
    def smtp_transport(self) -> str:
        if self.smtp_use_ssl:
            return "ssl"
        if self.smtp_use_tls:
            return "starttls"
        return "plain"


def load_settings() -> Settings:
    load_dotenv()
    settings = Settings()
    settings.ensure_directories()
    return settings
