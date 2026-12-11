import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(__file__).resolve().parent / "data"
# STORAGE_DIR lets deployments put uploads/results on a persistent volume
# (e.g. Fly.io mount at /data). Defaults to the backend folder for local dev.
_STORAGE_DIR = Path(os.environ.get("STORAGE_DIR") or BASE_DIR)
UPLOAD_DIR = _STORAGE_DIR / "uploads"
RESULTS_DIR = _STORAGE_DIR / "results"
GEOIP_DIR = _STORAGE_DIR / "geoip"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    frontend_origin: str = "http://localhost:5173"
    # Comma-separated extra allowed origins (e.g. https://vali-mail.netlify.app)
    frontend_origins: str = ""

    # Local default: SQLite. For production, set PostgreSQL URL and AUTO_CREATE_SCHEMA=false.
    database_url: str = Field(default="sqlite:///./email_validator.db")

    @field_validator("database_url")
    @classmethod
    def _psycopg3_driver(cls, v: str) -> str:
        """Accept URLs as hosting providers give them (Neon, Supabase, Render, Heroku).

        postgres:// and postgresql:// would make SQLAlchemy look for psycopg2;
        this app ships psycopg 3.
        """
        v = (v or "").strip()
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v
    # true for SQLite/dev (create_all). false for Postgres (use Alembic).
    auto_create_schema: bool = True

    # Connection pool (ignored for SQLite)
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_timeout: int = 30
    db_pool_recycle: int = 1800

    smtp_check_enabled: bool = True
    # Servers using greeting delays (e.g. Postfix postscreen, ~6 s) need more than 5 s
    smtp_timeout_seconds: int = 10
    dns_timeout_seconds: int = 3
    # Comma-separated resolver IPs (e.g. "127.0.0.1" for a local Unbound).
    # Empty = system resolvers from /etc/resolv.conf.
    dns_nameservers: str = ""
    bulk_max_rows: int = 50_000
    # Free plan: rows per bulk file
    free_bulk_max_rows: int = 1_000
    bulk_max_file_mb: int = 25
    max_network_concurrency: int = 40
    max_email_length: int = 254
    smtp_max_mx_attempts: int = 3
    # SMTP identity used in EHLO / MAIL FROM. Use a domain you control with
    # valid forward/reverse DNS in production — many servers reject example.com.
    smtp_helo_host: str = "verify.vali-mail.app"
    smtp_mail_from: str = "verify@vali-mail.app"
    smtp_port: int = 25

    # --- Bulk engine (50k rows in < 20 minutes) ---
    # Parallel DNS lookups (one per unique domain).
    bulk_dns_concurrency: int = 64
    # Parallel SMTP sessions across all domains.
    bulk_smtp_concurrency: int = 128
    # Parallel SMTP sessions to the same domain (be polite to small mail servers).
    bulk_smtp_sessions_per_domain: int = 3
    # Recipients checked per SMTP transaction before RSET.
    bulk_smtp_rcpts_per_transaction: int = 25
    # Hard wall-clock budget for the SMTP phase of a bulk job. Addresses that
    # have not been probed when the budget runs out are classified from
    # syntax/DNS/MX evidence only (marked confidence=medium).
    bulk_smtp_time_budget_seconds: int = 900
    # Circuit breaker: if this many SMTP connection attempts fail in a row with
    # no success at all, assume outbound port 25 is blocked and stop probing.
    bulk_smtp_circuit_breaker_failures: int = 12
    # How many bulk jobs run at the same time; extra jobs wait in a queue.
    bulk_max_concurrent_jobs: int = 2
    # Build an .xlsx workbook (Summary/Valid/Risky/Invalid/Unknown tabs).
    bulk_generate_xlsx: bool = True

    # Classification policy. When false (default), an address that passes
    # syntax, domain, MX, disposable, role and catch-all checks is "valid"
    # even if the mailbox itself could not be probed (Gmail/Outlook/Yahoo block
    # probes; many cloud hosts block port 25). Those rows get confidence=medium.
    # Set true for the strict mode: only SMTP-confirmed mailboxes are "valid".
    valid_requires_smtp_confirmation: bool = False
    # Major providers (gmail.com, outlook.com, …) are not probed by default.
    # Comma-separated list of those you DO want probed — only do this from a
    # server with a clean IP and a PTR record (e.g. "gmail.com,googlemail.com").
    smtp_probe_major_providers: str = ""
    # Mailboxes YOU own at Outlook.com / Hotmail / GMX (comma-separated). Their mail
    # servers answer "mailbox unavailable" both for a missing mailbox and when refusing
    # us; seeing them accept yours in the same session tells the two apart.
    smtp_control_mailboxes: str = ""
    # Max parallel SMTP sessions to one mail provider (google.com, outlook.com…),
    # across all domains hosted there. Protects your IP from being blocked.
    bulk_smtp_max_sessions_per_mx_provider: int = 10
    # Delivery results customers send us (delivered / hard bounce) change that customer's
    # own checks. From 2 up: results this many accounts agree on help every customer.
    # 0 = never shared; turn on only once your terms and privacy policy allow it.
    delivery_shared_min_accounts: int = 0
    # Retry addresses that got a temporary 4xx (greylisting) after this delay and again
    # 3.5 minutes later (many servers insist on 5 minutes), if the time budget allows.
    bulk_greylist_retry_delay_seconds: int = 120
    # Synchronous batch API limit (POST /api/v1/verify/batch)
    batch_max_emails: int = 200

    # Customers can open their uploaded lists, results and history for user_data_days,
    # the admin can download the lists for admin_data_days; then the files and email
    # addresses are deleted for everyone.
    user_data_days: int = Field(default=2, ge=1)
    admin_data_days: int = Field(default=7, ge=1)
    # The counts behind the charts (no addresses) and deleted customers' details are
    # kept this long (0 = forever).
    data_retention_days: int = 30

    # Location (city, region, country) next to sign-in IP addresses, looked up
    # on this server in the free DB-IP Lite database (no IP leaves the server).
    # The ~130 MB file is downloaded to STORAGE_DIR/geoip and refreshed monthly.
    geoip_enabled: bool = True

    # Behind Caddy/Nginx set true so rate limits use the real client IP.
    trust_proxy_headers: bool = False

    # Spamhaus Data Query Service key. Required for commercial use of Spamhaus
    # blocklists (public mirrors are non-commercial/low-volume only and refuse
    # queries from public resolvers). Empty = public mirrors.
    spamhaus_dqs_key: str = ""

    # Bulk job completion webhooks (signed with HMAC-SHA256)
    webhook_signing_secret: str = ""
    webhook_timeout_seconds: int = 10

    rate_limit_per_minute: int = 120
    app_name: str = "Vali-Mail"
    app_version: str = "1.7.0"

    # Auth / JWT
    jwt_secret: str = "vali-mail-dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24  # 24 hours
    # Failed sign-ins, counted per email over login_window_minutes: after
    # login_captcha_after the CAPTCHA is required (when Turnstile is set up), after
    # login_lock_after sign-in pauses for login_lock_minutes. An IP address that fails
    # login_ip_captcha_after times (many accounts) must also pass the CAPTCHA.
    login_window_minutes: int = 15
    login_captcha_after: int = 3
    login_lock_after: int = 10
    login_lock_minutes: int = 15
    login_ip_captcha_after: int = 10
    # Per IP address, for sign-in, sign-up, password reset and two-step codes
    auth_rate_limit_per_minute: int = 20
    seed_admin_email: str = "admin@example.com"
    seed_admin_password: str = "Admin@12345"
    seed_admin_name: str = "Vali-Mail Admin"

    # Google sign-in (OAuth 2.0 Web client ID from Google Cloud Console).
    # Empty = the "Continue with Google" button is hidden.
    google_client_id: str = ""

    # Cloudflare Turnstile (free CAPTCHA) on sign-up and "forgot password".
    # Keys from dash.cloudflare.com → Turnstile. Both empty = no CAPTCHA.
    turnstile_site_key: str = ""
    turnstile_secret_key: str = ""

    # Email verification at sign-up. When true, a new email/password account
    # can sign in but cannot use any service until it clicks the emailed link.
    # (Google sign-ups and completed password resets
    # count as verified.)
    require_email_verification: bool = True
    email_verification_token_hours: int = 24
    email_verification_cooldown_seconds: int = 60

    # Password reset
    password_reset_token_minutes: int = 30
    # Minimum seconds between two reset emails for the same account
    password_reset_cooldown_seconds: int = 60
    # Public URL of the web app, used in emailed links. Empty = FRONTEND_ORIGIN.
    frontend_base_url: str = ""
    # Public address of the API, only when it is not on the app's own domain (e.g. Render)
    public_api_base_url: str = ""

    # Outbound email (password reset etc.) — any SMTP relay: Gmail/Workspace
    # app password, SendGrid, Mailgun, Amazon SES, Brevo, Postmark…
    # Empty host = emails are not sent; in development the link is logged.
    mail_smtp_host: str = ""
    mail_smtp_port: int = 587
    mail_smtp_username: str = ""
    mail_smtp_password: str = ""
    # starttls (port 587) | ssl (port 465) | none
    mail_smtp_security: str = "starttls"
    mail_from: str = "Vali-Mail <no-reply@vali-mail.app>"
    # HTTPS email API instead of SMTP — for hosts that block SMTP ports
    # (e.g. Render's free plan). Takes priority over MAIL_SMTP_* when set.
    brevo_api_key: str = ""

    # Privacy / encryption
    # Dedicated key preferred; falls back to jwt_secret if empty
    data_encryption_key: str = "vali-mail-data-key-change-me"
    # Admins can download customers' uploaded lists (Admin -> Uploads); false = nobody but the owner
    privacy_admin_can_view_all: bool = True

    # Credits
    # Signup grant = the Free plan's first month (keep equal to plan_free_credits)
    welcome_credits: int = 250
    seed_admin_credits: int = 10_000
    # PAYG top-up packs are defined in app/services/credits.py (PACKS)
    # Named monthly plans (allotment granted on assign / monthly refill)
    plan_free_credits: int = 250
    plan_starter_credits: int = 25_000
    plan_growth_credits: int = 150_000
    plan_business_credits: int = 500_000
    plan_scale_credits: int = 2_250_000
    # Shown on the "Enterprise: Contact us" pricing card (optional)
    sales_contact_email: str = ""
    plan_period_days: int = 30
    # Subscription credits stay usable this long after a paid plan is cancelled
    plan_cancel_grace_days: int = 90
    # Monthly running cost (hosting, DNS, mail...) for "cost per 1,000 checks" in Analytics; 0 = not set
    monthly_infra_cost_usd: float = 0.0
    # Fair billing: do not keep charges for inconclusive verify results
    credit_refund_unknown: bool = True
    credit_cost_verify: int = 1
    credit_cost_bulk_row: int = 1
    credit_cost_finder: int = 2
    credit_cost_activity: int = 1
    credit_cost_server_test: int = 1
    credit_cost_dmarc: int = 1
    credit_cost_blacklist: int = 1

    # Email activity / ESP engagement
    # heuristic | demo_esp | blended
    # heuristic by default: demo_esp / blended show *simulated* opens/clicks,
    # which must never be presented to customers as real data.
    activity_provider: str = "heuristic"
    # Shared secret for ESP webhook ingestion (Authorization: Bearer … or X-Webhook-Secret)
    engagement_webhook_secret: str = "vali-mail-engagement-webhook-dev"

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() in {"production", "prod"}

    @property
    def public_app_url(self) -> str:
        return (self.frontend_base_url or self.frontend_origin).rstrip("/")

    @property
    def public_api_url(self) -> str:
        """Where mail apps reach the API (one-click unsubscribe). Same site by default
        (Caddy serves /api next to the app); set PUBLIC_API_BASE_URL when the API is elsewhere."""
        return (self.public_api_base_url or self.public_app_url).rstrip("/")

    @property
    def mail_enabled(self) -> bool:
        return bool(self.mail_smtp_host.strip() or self.brevo_api_key.strip())

    def control_mailboxes(self) -> list[str]:
        return [m.strip().lower() for m in self.smtp_control_mailboxes.split(",") if "@" in m]

    def probe_major_providers(self) -> frozenset[str]:
        return frozenset(
            d.strip().lower() for d in self.smtp_probe_major_providers.split(",") if d.strip()
        )


DEFAULT_SECRETS = {
    "jwt_secret": "vali-mail-dev-secret-change-me",
    "data_encryption_key": "vali-mail-data-key-change-me",
    "engagement_webhook_secret": "vali-mail-engagement-webhook-dev",
}
DEFAULT_ADMIN_PASSWORD = "Admin@12345"


def validate_production_settings(settings: "Settings") -> list[str]:
    """Return a list of problems that must be fixed before running in production."""
    problems: list[str] = []
    if not settings.is_production:
        return problems
    for name, default in DEFAULT_SECRETS.items():
        value = getattr(settings, name) or ""
        if value == default or len(value) < 32:
            problems.append(
                f"{name.upper()} must be set to a random value of at least 32 characters"
            )
    if settings.database_url.startswith("sqlite"):
        problems.append("WARNING: DATABASE_URL is SQLite; PostgreSQL is recommended in production")
    if settings.seed_admin_password == DEFAULT_ADMIN_PASSWORD:
        problems.append(
            "SEED_ADMIN_PASSWORD is the public default; set a strong one (or remove the seed admin)"
        )
    if bool(settings.turnstile_site_key.strip()) != bool(settings.turnstile_secret_key.strip()):
        problems.append(
            "WARNING: set both TURNSTILE_SITE_KEY and TURNSTILE_SECRET_KEY (or neither); the CAPTCHA is off until both are set"
        )
    if not settings.mail_enabled:
        problems.append(
            "WARNING: no mail provider is set (MAIL_SMTP_HOST or BREVO_API_KEY); password reset emails cannot be sent"
            + (
                " and new email/password sign-ups can never verify their address "
                "(set MAIL_SMTP_* or REQUIRE_EMAIL_VERIFICATION=false)"
                if settings.require_email_verification
                else ""
            )
        )
    return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()
