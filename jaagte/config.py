from pydantic_settings import BaseSettings, SettingsConfigDict

# The longest per-site timeout the API accepts. The claim lease must outlast it.
MAX_TIMEOUT_SECONDS = 60


class Settings(BaseSettings):
    """Everything comes from environment variables (or a .env file in development)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    database_url: str = "postgresql://jaagte:jaagte@localhost:5432/jaagte"
    redis_url: str = "redis://localhost:6379/0"
    admin_token: str = ""

    port: int = 8000  # used by jaagte.solo
    repo_url: str = ""  # shown as a "Code" link on the status page
    demo: bool = False  # let visitors break a demo site; needs a single web process
    demo_interval_seconds: int = 3
    visitor_sites: bool = False  # let anyone watch a few sites from the home page
    naps: bool = False  # the host stops the app when nobody visits; the home page says so
    render_external_hostname: str = ""  # set by Render: our own address

    # Worker
    concurrency: int = 100
    poll_seconds: float = 0.5
    claim_lease_seconds: float = MAX_TIMEOUT_SECONDS + 30
    reconcile_seconds: float = 30
    keep_checks_days: int = 35

    # Alerts
    alert_send_timeout_seconds: float = 20
    alert_lease_seconds: float = 60
    alert_max_attempts: int = 12

    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    telegram_api_base: str = "https://api.telegram.org"

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_security: str = "starttls"  # starttls | tls | none
    alert_email_from: str = ""
    alert_email_to: str = ""
