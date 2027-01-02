from decimal import Decimal
from functools import lru_cache
from urllib.parse import urlsplit

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PLACEHOLDER_SECRET = "replace-before-use"  # noqa: S105 - rejected outside development


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    app_env: str = "development"  # development | test | production
    database_url: str = "postgresql+psycopg://fulfillment:change-me-local-only@localhost:5432/fulfillment"
    # Empty means "no Redis": rate limits are then counted per process.
    redis_url: str = ""
    secret_key: str = PLACEHOLDER_SECRET
    public_base_url: str = "http://localhost:3000"
    cookie_secure: bool = False
    session_hours: int = 12

    storage_dir: str = "var/uploads"
    max_upload_mb: int = 10
    max_files_per_request: int = 5

    supported_currencies: str = "ZAR,USD"
    default_country: str = "ZA"

    # Quotes below the floor or above a threshold are flagged before approval.
    margin_floor_pct: Decimal = Decimal("15")
    high_value_zar: Decimal = Decimal("250000")
    high_value_usd: Decimal = Decimal("15000")

    invoice_due_days: int = 30

    business_timezone: str = "Africa/Johannesburg"
    business_start_hour: int = 8
    business_end_hour: int = 17
    business_holidays: str = ""  # comma separated ISO dates

    # "manual" lists ready-written messages for a person to send from their own email or WhatsApp.
    email_provider: str = "fake"  # fake | smtp | manual | disabled
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = True
    email_from: str = "Upkip <no-reply@upkip.invalid>"
    sms_provider: str = "fake"  # fake | disabled
    whatsapp_provider: str = "fake"  # fake | cloud | manual | disabled
    # Meta's WhatsApp Cloud API, used when WHATSAPP_PROVIDER=cloud.
    whatsapp_phone_id: str = ""
    whatsapp_token: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_verify_token: str = ""
    whatsapp_template: str = "upkip_update"
    whatsapp_template_language: str = "en"
    whatsapp_graph_url: str = "https://graph.facebook.com/v27.0"
    payment_provider: str = "fake"  # fake | disabled
    webhook_secret: str = "local-webhook-secret"  # noqa: S105 - rejected outside development

    # Copies client requests to the Outreach dashboard. Empty means off.
    outreach_intake_url: str = ""
    # Also checks enquiries arriving from the public website. At least 32 characters.
    intake_secret: str = ""

    job_max_attempts: int = 5
    job_backoff_seconds: int = 30

    @property
    def currencies(self) -> list[str]:
        return [c.strip() for c in self.supported_currencies.split(",") if c.strip()]

    @property
    def outreach_url(self) -> str:
        """Address of the Outreach dashboard, for the staff menu."""
        url = urlsplit(self.outreach_intake_url)
        return f"{url.scheme}://{url.netloc}" if url.netloc else ""

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @model_validator(mode="after")
    def check(self) -> "Settings":
        allowed = {
            "email_provider": {"fake", "smtp", "manual", "disabled"},
            "sms_provider": {"fake", "disabled"},
            "whatsapp_provider": {"fake", "cloud", "manual", "disabled"},
            "payment_provider": {"fake", "disabled"},
        }
        for field, values in allowed.items():
            if getattr(self, field) not in values:
                raise ValueError(f"{field.upper()} must be one of {sorted(values)}; no other adapter exists yet")
        if self.email_provider == "smtp" and not self.smtp_host:
            raise ValueError("SMTP_HOST is required when EMAIL_PROVIDER=smtp")
        if self.whatsapp_provider == "cloud":
            needed = ("whatsapp_phone_id", "whatsapp_token", "whatsapp_app_secret", "whatsapp_verify_token")
            if missing := [n.upper() for n in needed if not getattr(self, n)]:
                raise ValueError(f"WHATSAPP_PROVIDER=cloud also needs {', '.join(missing)}")
        if self.outreach_intake_url:
            url = urlsplit(self.outreach_intake_url)
            if url.scheme != "https" and url.hostname not in ("localhost", "127.0.0.1"):
                raise ValueError("OUTREACH_INTAKE_URL must start with https://")
            if len(self.intake_secret) < 32:
                raise ValueError("INTAKE_SECRET must be at least 32 characters when OUTREACH_INTAKE_URL is set")
        if self.is_production:
            problems = []
            if self.secret_key == PLACEHOLDER_SECRET or len(self.secret_key) < 32:
                problems.append("SECRET_KEY must be a random value of at least 32 characters")
            if self.webhook_secret == "local-webhook-secret" or len(self.webhook_secret) < 32:  # noqa: S105
                problems.append("WEBHOOK_SECRET must be a random value of at least 32 characters")
            if not self.cookie_secure:
                problems.append("COOKIE_SECURE must be true")
            if not self.redis_url:
                problems.append("REDIS_URL is required")
            problems += [f"{f.upper()}=fake is not allowed" for f in allowed if getattr(self, f) == "fake"]
            if problems:
                raise ValueError("Unsafe production configuration: " + "; ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
