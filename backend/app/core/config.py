from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PLACEHOLDER_ENCRYPTION_KEYS = {
    "change-me",
    "changeme",
    "replace-with-a-long-random-value",
}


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
    # How often a request may refresh user_sessions.last_seen_at. The idle
    # timeout is measured in days, so avoiding a write every minute keeps the
    # hot auth path read-mostly without weakening idle expiry.
    auth_session_touch_minutes: int = 5
    auth_cookie_name: str = "palaro_session"
    auth_csrf_cookie_name: str = "palaro_csrf"
    auth_cookie_secure: bool = False
    auth_invite_hours: int = 72
    auth_login_max_attempts: int = 5
    auth_login_lock_minutes: int = 15
    admin_require_2fa: bool = True
    auth_two_factor_challenge_minutes: int = 10
    auth_two_factor_max_attempts: int = 5
    # Reversible encryption for TOTP secrets at rest. Generate a value with
    # ``python -c "import secrets; print(secrets.token_urlsafe(48))"``.
    # Required whenever AUTH_COOKIE_SECURE is on; empty keeps local dev plain.
    field_encryption_key: str = ""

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

    # ---- Public product / marketing surface ----
    public_app_name: str = "PaLaro"
    support_email: str = "support@palaro.local"
    terms_version: str = "2026-11-01"
    privacy_version: str = "2026-11-01"
    minimum_age: int = 18
    # Business identity shown on the legal pages once registration is complete.
    # Leave empty until the details are verified; the pages then keep their
    # generic "details on receipts" wording.
    legal_business_name: str = ""
    legal_business_address: str = ""
    legal_business_registration: str = ""
    legal_business_tin: str = ""

    # ---- Self-serve signup ----
    # Off by default, so an unconfigured deployment stays invite-only.
    signup_enabled: bool = False
    signup_require_email_verification: bool = True
    # Optional shared access code required at signup. Empty means open signup
    # once ``signup_enabled`` is true.
    signup_access_code: str = ""
    auth_email_verification_hours: int = 48
    auth_password_reset_hours: int = 4
    auth_max_recovery_codes: int = 10

    # When true, a queued email is sent on the request that queued it and the
    # outbox row records the result. Off by default: SMTP latency belongs in
    # the outbox worker, not in public signup/reset or admin requests.
    email_send_inline: bool = False

    # Reverse-proxy peers whose X-Forwarded-For header is trusted. Requests
    # from any other address use the socket peer IP, so clients cannot spoof
    # their rate-limit identity by sending an X-Forwarded-For header directly.
    trusted_proxies: list[str] = ["127.0.0.1/32", "::1/128"]

    # ---- Abuse protection ----
    # In-process for a single API worker. Move to Redis before adding workers.
    rate_limit_enabled: bool = True
    rate_limit_window_seconds: int = 60
    rate_limit_signup_per_hour: int = 10
    rate_limit_login_per_minute: int = 12
    rate_limit_forgot_per_hour: int = 8
    rate_limit_public_per_minute: int = 60
    rate_limit_expensive_per_minute: int = 30

    # Cloudflare Turnstile (optional). When both keys are set, signup and
    # password-reset requests must include a valid token.
    turnstile_secret_key: str = ""
    turnstile_site_key: str = ""

    # ---- Billing provider abstraction ----
    # ``stripe``, ``paymongo``, or ``manual`` (admin-activated payments).
    billing_provider: str = "stripe"
    billing_currency: str = "PHP"
    billing_tax_inclusive: bool = True
    paymongo_secret_key: str = ""
    paymongo_public_key: str = ""
    paymongo_webhook_secret: str = ""
    stripe_portal_return_url: str = ""

    # ---- Observability ----
    # Request logs are always emitted with an X-Request-ID; set LOG_JSON=true
    # to emit one JSON object per line for log shippers and alert rules.
    log_level: str = "INFO"
    log_json: bool = False
    # Requests slower than this are logged at WARNING with slow=true.
    slow_request_ms: int = 2000
    # Admin health reports an error when queued mail is older than this.
    email_stuck_minutes: int = 30

    # ML
    model_version: str = "0.1.0"
    model_artifact_path: str = "ml/model_artifacts/xgb_model.ubj"
    feature_columns_path: str = "ml/model_artifacts/feature_columns.json"
    player_model_dir: str = "ml/model_artifacts/player"
    team_market_model_dir: str = "ml/model_artifacts/team_markets"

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

    # Team markets (moneyline / spread / total). The bulk endpoint is cheap:
    # three markets x one region unit. Up to ten bookmakers count as one unit.
    odds_team_bookmakers: str = "onexbet,betway,pinnacle"
    odds_team_regions: str = ""
    odds_team_markets: str = "h2h,spreads,totals"
    odds_team_min_credits: int = 50

    @model_validator(mode="after")
    def _require_production_encryption_key(self) -> "Settings":
        """Fail fast instead of silently storing TOTP secrets in plaintext.

        Secure cookies are the reliable signal that this is a real HTTPS
        deployment. Local development leaves ``auth_cookie_secure`` false and
        keeps the plaintext fallback for convenience.
        """
        if self.auth_cookie_secure and not self.field_encryption_key.strip():
            raise ValueError(
                "FIELD_ENCRYPTION_KEY is required when AUTH_COOKIE_SECURE=true. "
                "Generate one with: python -c \"import secrets; "
                'print(secrets.token_urlsafe(48))"'
            )
        if self.auth_cookie_secure:
            key = self.field_encryption_key.strip()
            if (
                len(key) < 32
                or key.lower() in _PLACEHOLDER_ENCRYPTION_KEYS
            ):
                raise ValueError(
                    "FIELD_ENCRYPTION_KEY must be at least 32 characters and "
                    "must not be the example placeholder."
                )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
