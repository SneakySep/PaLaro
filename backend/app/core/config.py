from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment / backend/.env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "PaLaro API"
    version: str = "0.1.0"
    # Keep Swagger disabled on a public deployment unless you protect it.
    enable_docs: bool = True

    # Database — must be set via DATABASE_URL in .env
    database_url: str

    # CORS — restrict to known origins; set via CORS_ORIGINS in .env
    cors_origins: list[str] = []

    # Authentication
    auth_session_days: int = 30
    auth_session_idle_days: int = 7
    auth_cookie_name: str = "palaro_session"
    auth_csrf_cookie_name: str = "palaro_csrf"
    auth_cookie_secure: bool = False
    auth_invite_hours: int = 72
    auth_login_max_attempts: int = 5
    auth_login_lock_minutes: int = 15
    admin_require_2fa: bool = True
    auth_two_factor_challenge_minutes: int = 10
    auth_two_factor_max_attempts: int = 5

    # Email delivery. Works with any SMTP provider (Resend, Postmark, SES...).
    # Leave smtp_host empty to keep the copyable-link invite flow only.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_from_name: str = "PaLaro"
    smtp_starttls: bool = True
    smtp_timeout_seconds: float = 20.0
    public_app_url: str = "http://localhost:3000"

    # Stripe billing. Disabled until a secret key and webhook secret are set.
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    stripe_checkout_success_url: str = ""
    stripe_checkout_cancel_url: str = ""
    billing_access_days: int = 30

    # ML
    model_version: str = "0.1.0"
    model_artifact_path: str = "ml/model_artifacts/xgb_model.ubj"
    feature_columns_path: str = "ml/model_artifacts/feature_columns.json"
    player_model_dir: str = "ml/model_artifacts/player"

    # Live data sync. Runs in-process with uvicorn by default; use the
    # standalone ``scripts.sync_live`` worker and set this to false if you run
    # multiple API workers.
    live_sync_enabled: bool = True
    live_sync_interval_seconds: int = 600
    live_sync_initial_delay_seconds: int = 10
    live_sync_lookback_days: int = 2
    live_sync_horizon_days: int = 8
    live_sync_box_batch: int = 40
    live_sync_reconcile_hours: int = 6

    # nba_api
    nba_user_agent: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    )

    # Sportsbook lines (The Odds API). Leave the key empty to run with manual
    # lines imported from CSV; the API is only called by ``scripts.sync_odds``.
    odds_api_key: str = ""
    odds_api_base_url: str = "https://api.the-odds-api.com"
    # Comma-separated regions or bookmaker keys. ``bookmakers`` wins when set.
    odds_api_regions: str = "us"
    odds_api_bookmakers: str = ""
    # Display/price with this book first when it covers the slate.
    odds_preferred_book: str = ""
    odds_http_timeout_seconds: float = 20.0
    # Daily snapshot budget. One event with five markets costs five credits;
    # the free 500-credit plan supports about 100 event requests per month.
    odds_sync_max_events: int = 1
    odds_sync_min_credits: int = 50


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
