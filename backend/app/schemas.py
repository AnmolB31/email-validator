from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.services.account_validation import (
    validate_email_address_value,
    validate_full_name,
    validate_password,
    validate_username,
)


StatusLiteral = Literal["valid", "invalid", "risky", "unknown"]
RiskLiteral = Literal["low", "medium", "high", "unknown"]
SmtpStatusLiteral = Literal["accepted", "rejected", "unknown", "blocked", "timeout", "skipped"]
RoleLiteral = Literal["admin", "user"]
PlanLiteral = Literal["free", "starter", "growth", "business", "scale"]


class RegisterRequest(BaseModel):
    email: EmailStr
    username: str = Field(..., min_length=3, max_length=30)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=120)
    captcha_token: str | None = Field(default=None, max_length=4096)

    @field_validator("username")
    @classmethod
    def _username(cls, v: str) -> str:
        return validate_username(v)

    @field_validator("full_name")
    @classmethod
    def _full_name(cls, v: str) -> str:
        return validate_full_name(v)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return validate_email_address_value(str(v))

    @field_validator("password")
    @classmethod
    def _password(cls, v: str) -> str:
        return validate_password(v)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)
    # Needed only after repeated failures (the server answers captcha_required)
    captcha_token: str | None = Field(default=None, max_length=4096)


class MfaChallengeResponse(BaseModel):
    """Password accepted; the account uses two-step sign-in, so a code comes next."""

    mfa_required: Literal[True] = True
    mfa_token: str


class MfaVerifyRequest(BaseModel):
    mfa_token: str = Field(..., min_length=20, max_length=2048)
    code: str = Field(..., min_length=6, max_length=32)


class MfaCodeRequest(BaseModel):
    code: str = Field(..., min_length=6, max_length=32)


class MfaSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str
    qr_svg: str


class MfaRecoveryCodesResponse(BaseModel):
    recovery_codes: list[str]


class GoogleAuthRequest(BaseModel):
    # ID token (JWT) returned by Google Identity Services
    credential: str = Field(..., min_length=20, max_length=4096)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr
    captcha_token: str | None = Field(default=None, max_length=4096)


class NewsletterRequest(BaseModel):
    email: EmailStr


class ResetTokenRequest(BaseModel):
    token: str = Field(..., min_length=20, max_length=200)


class ResetPasswordRequest(ResetTokenRequest):
    password: str = Field(..., min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def _password(cls, v: str) -> str:
        return validate_password(v)


class MessageResponse(BaseModel):
    message: str


class AuthConfigResponse(BaseModel):
    google_client_id: str | None = None
    password_reset_enabled: bool = True
    turnstile_site_key: str | None = None


class UserPublic(BaseModel):
    id: int
    email: str
    username: str = ""
    full_name: str
    role: RoleLiteral
    plan: PlanLiteral = "free"
    plan_period_start: datetime | None = None
    is_active: bool
    email_verified: bool = True
    created_at: datetime
    service_grants: dict[str, bool] | None = None
    # False for Google-only accounts (they can add one via "Forgot password")
    has_password: bool = True
    google_linked: bool = False
    mfa_enabled: bool = False
    mfa_recovery_codes_left: int = 0

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserPublic
    session_id: str | None = None
    # Shown once to the user (e.g. "account linked to Google")
    notice: str | None = None


class AdminUpdateUserRequest(BaseModel):
    username: str | None = Field(None, min_length=3, max_length=30)
    full_name: str | None = Field(None, min_length=2, max_length=120)
    role: RoleLiteral | None = None
    is_active: bool | None = None
    password: str | None = Field(None, min_length=8, max_length=128)
    # Admin override, e.g. a customer whose verification email is blocked
    email_verified: bool | None = None

    @field_validator("username")
    @classmethod
    def _username(cls, v: str | None) -> str | None:
        return validate_username(v) if v is not None else v

    @field_validator("full_name")
    @classmethod
    def _full_name(cls, v: str | None) -> str | None:
        return validate_full_name(v) if v is not None else v

    @field_validator("password")
    @classmethod
    def _password(cls, v: str | None) -> str | None:
        return validate_password(v) if v is not None else v


class UsersListResponse(BaseModel):
    items: list[UserPublic]
    total: int


class AdminOverviewResponse(BaseModel):
    total_users: int
    active_users: int
    admin_users: int
    disabled_users: int
    active_sessions: int
    total_verifications: int
    total_bulk_jobs: int
    privacy_admin_can_view_all: bool
    database: str
    app_version: str
    environment: str


class AdminSessionItem(BaseModel):
    id: str
    user_id: int
    user_email: str
    user_role: str
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None
    ip_address: str | None
    location: str | None = None  # "City, Region, Country" of ip_address
    user_agent: str | None
    is_active: bool


class AdminSessionsResponse(BaseModel):
    items: list[AdminSessionItem]
    total: int


class AdminUploadItem(BaseModel):
    job_id: str
    user_email: str
    filename: str
    status: str
    total: int
    created_at: datetime
    expires_at: datetime
    results_ready: bool


class AdminUploadsResponse(BaseModel):
    items: list[AdminUploadItem]
    total: int


class CreditPackInfo(BaseModel):
    id: str
    name: str
    credits: int
    price_usd: float = 0
    price_per_1000_usd: float = 0
    blurb: str = ""
    popular: bool = False


class PlanInfo(BaseModel):
    id: str
    name: str
    monthly_credits: int
    price_usd: float = 0
    # Always 10 × price_usd
    annual_price_usd: float = 0
    # Cost per 1,000 checks; null for free plans
    price_per_1000_usd: float | None = None
    # Keys of PLAN_COMPARISON_ROWS this plan includes, and its support level
    includes: list[str] = []
    support: str = ""
    blurb: str = ""
    popular: bool = False
    features: list[str] = []


class EnterpriseOffer(BaseModel):
    name: str = "Enterprise"
    min_monthly_credits: int
    contact_email: str | None = None
    blurb: str = ""
    features: list[str] = []
    includes: list[str] = []
    support: str = ""


class ComparisonRow(BaseModel):
    key: str
    label: str


class ServiceCatalogItem(BaseModel):
    id: str
    name: str
    group: str


class CreditsMeResponse(BaseModel):
    balance: int
    plan: PlanLiteral
    plan_period_start: datetime | None = None
    plan_period_days: int
    # Subscription credits inside `balance`, and when they expire (only after a cancellation)
    plan_credits: int = 0
    plan_credits_expire_at: datetime | None = None
    # Most email rows one bulk file may hold for this account (see bulk_row_limit)
    bulk_max_rows: int
    refund_unknown: bool
    prices: dict[str, int]
    packs: list[CreditPackInfo]
    plans: list[PlanInfo]
    enterprise: EnterpriseOffer | None = None
    comparison_rows: list[ComparisonRow] = []
    service_grants: dict[str, bool]
    service_catalog: list[ServiceCatalogItem]


class PublicCatalogResponse(BaseModel):
    """Plans and packs for visitors who are not signed in (the website's pricing)."""

    refund_unknown: bool
    packs: list[CreditPackInfo]
    plans: list[PlanInfo]
    enterprise: EnterpriseOffer | None = None
    comparison_rows: list[ComparisonRow] = []


class AdminServiceGrantsRequest(BaseModel):
    grants: dict[str, bool]


class AdminServiceGrantsResponse(BaseModel):
    user_id: int
    email: str
    grants: dict[str, bool]
    catalog: list[ServiceCatalogItem]


class AdminAnalyticsInsight(BaseModel):
    severity: Literal["info", "positive", "warning", "critical"]
    title: str
    detail: str


class DeletedUserPublic(BaseModel):
    id: int
    former_user_id: int
    email: str
    username: str
    full_name: str
    role: RoleLiteral
    plan: PlanLiteral = "free"
    account_created_at: datetime | None = None
    deleted_at: datetime
    deleted_by_admin_email: str | None = None
    reason: str | None = None
    verification_count: int = 0
    bulk_job_count: int = 0
    credits_spent: int = 0
    credits_granted: int = 0
    credits_refunded: int = 0
    balance_at_deletion: int = 0
    status_distribution: dict[str, int] = {}


class DeletedUsersListResponse(BaseModel):
    items: list[DeletedUserPublic]
    total: int


class AdminDeleteUserRequest(BaseModel):
    reason: str | None = Field(None, max_length=255)


class AdminDeleteUserResponse(BaseModel):
    message: str
    deleted: DeletedUserPublic


class SmtpReadinessCheck(BaseModel):
    id: str
    label: str
    ok: bool
    detail: str


class SmtpReadinessResponse(BaseModel):
    """Whether this server can get mailbox-level answers from mail servers."""

    ready: bool
    checks: list[SmtpReadinessCheck]


class AdminPriceItem(BaseModel):
    """One editable price: a paid plan (monthly; annual is derived) or a pack."""

    id: str  # "plan:starter", "pack:topup_1500"
    kind: Literal["plan", "pack"]
    name: str
    credits: int
    price_usd: float
    default_price_usd: float


class AdminPriceListResponse(BaseModel):
    items: list[AdminPriceItem]
    annual_months_charged: int
    cache_seconds: int


class AdminPriceUpdateRequest(BaseModel):
    """Prices to change, in USD. null puts an item back on its default price."""

    prices: dict[str, float | None] = Field(min_length=1, max_length=50)


class AdminFreeCreditsResponse(BaseModel):
    """The Free plan's monthly credits: what every account gets on sign-up and is
    topped back up to on the 1st of each month."""

    credits: int
    default_credits: int
    # True once an admin has set it (False = the server default applies)
    customized: bool
    cache_seconds: int


class AdminFreeCreditsUpdateRequest(BaseModel):
    """null goes back to the server default."""

    credits: int | None = Field(..., ge=0, le=1_000_000)


class AdminRevenue(BaseModel):
    """Money metrics, in USD; rates cover the last `window_days` days."""

    window_days: int
    mrr_usd: float
    arr_usd: float
    paying_customers: int
    arpc_usd: float | None
    churned_customers: int
    churn_rate: float | None
    converted_customers: int
    conversion_rate: float | None
    unused_prepaid_credits: int
    checks: int
    monthly_cost_usd: float | None
    cost_per_1000_checks_usd: float | None
    lowest_price_per_1000_usd: float


class AdminAnalyticsResponse(BaseModel):
    total_users: int
    end_users: int
    deleted_users_total: int = 0
    users_ever: int = 0
    active_users_7d: int
    new_users_14d: int
    verifications_total: int
    verifications_14d: int
    bulk_jobs_total: int
    bulk_jobs_14d: int
    credits_spent_total: int
    credits_granted_total: int
    credits_refunded_total: int
    credits_in_wallets: int
    avg_credits_per_user: float
    utilization_rate: float
    paid_plan_percent: float
    valid_rate: float
    invalid_rate: float
    risky_rate: float
    unknown_rate: float
    plan_distribution: dict[str, int]
    status_distribution: dict[str, int]
    activity_14d: list[dict[str, Any]]
    credits_burn_14d: list[dict[str, Any]]
    top_services: list[dict[str, Any]]
    recent_deletions: list[DeletedUserPublic] = []
    insights: list[AdminAnalyticsInsight]
    revenue: AdminRevenue


class CreditLedgerItem(BaseModel):
    id: int
    delta: int
    balance_after: int
    reason: str
    service_key: str | None
    ref_id: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class CreditLedgerResponse(BaseModel):
    items: list[CreditLedgerItem]
    total: int
    page: int
    page_size: int
    balance: int


class AdminQueryUserResult(BaseModel):
    user: UserPublic
    balance: int
    grants: dict[str, bool]
    verification_count: int
    bulk_job_count: int
    recent_ledger: list[CreditLedgerItem]


class AdminQueryResponse(BaseModel):
    query: str
    matched: bool
    result: AdminQueryUserResult | None = None
    message: str | None = None


class AdminCreditGrantRequest(BaseModel):
    user_id: int
    amount: int = Field(..., gt=0, le=1_000_000)
    note: str = Field(default="Admin top-up", max_length=255)


class AdminCreditPackGrantRequest(BaseModel):
    user_id: int
    pack_id: str = Field(..., min_length=1, max_length=32)


class AdminAssignPlanRequest(BaseModel):
    user_id: int
    plan_id: PlanLiteral
    grant_credits: bool = True
    # Annual = 10 × the monthly price, paid once upfront; credits still arrive month by month
    billing: Literal["monthly", "annual"] = "monthly"


class AdminCreditGrantResponse(BaseModel):
    user_id: int
    balance: int
    message: str
    plan: PlanLiteral | None = None


class VerifyRequest(BaseModel):
    email: str = Field(..., min_length=1, max_length=320)


class CheckStatus(BaseModel):
    status: str
    reason: str | None = None


class MxCheck(BaseModel):
    status: str
    hosts: list[dict[str, Any]] = Field(default_factory=list)
    reason: str | None = None


class DisposableCheck(BaseModel):
    value: bool


class RoleBasedCheck(BaseModel):
    value: bool
    prefix: str | None = None


class SmtpCheck(BaseModel):
    status: str
    reason: str | None = None
    confident: bool = False


class CatchAllCheck(BaseModel):
    value: bool | None = None
    reason: str | None = None


class VerificationChecks(BaseModel):
    syntax: CheckStatus
    domain: CheckStatus
    mx: MxCheck
    disposable: DisposableCheck
    role_based: RoleBasedCheck
    smtp: SmtpCheck
    catch_all: CatchAllCheck


class VerificationGate(BaseModel):
    id: str
    label: str
    required: bool
    passed: bool
    state: Literal["pass", "fail", "unknown"]
    detail: str


class VerifyResponse(BaseModel):
    email: str
    normalized_email: str | None
    status: StatusLiteral
    sub_status: str | None = None
    score: float
    risk: RiskLiteral
    send_recommendation: Literal["safe_to_send", "do_not_send", "caution"] = "caution"
    confidence: Literal["high", "medium", "low"] = "low"
    catch_all_score: int | None = None
    free_email: bool = False
    did_you_mean: str | None = None
    account: str | None = None
    domain: str | None = None
    domain_age_days: int | None = None
    smtp_provider: str | None = None
    mx_found: bool = False
    mx_record: str | None = None
    firstname: str | None = None
    lastname: str | None = None
    checks: VerificationChecks
    score_reasons: list[str]
    verification_gates: list[VerificationGate] = Field(default_factory=list)
    verified_at: datetime


class BatchVerifyRequest(BaseModel):
    emails: list[str] = Field(..., min_length=1, max_length=1000)


class BatchVerifyResponse(BaseModel):
    total: int
    counts: dict[str, int]
    results: list[dict[str, Any]]


class BulkJobCreateResponse(BaseModel):
    job_id: str
    status: str
    total: int
    unique_total: int | None = None
    duplicates_removed: int = 0
    message: str


class BulkJobStatusResponse(BaseModel):
    job_id: str
    filename: str
    status: str
    total: int
    processed: int
    valid_count: int
    invalid_count: int
    risky_count: int
    unknown_count: int
    progress_percent: float
    phase: str | None = None
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None
    expires_at: datetime
    elapsed_seconds: float | None = None
    rows_per_second: float | None = None
    eta_seconds: float | None = None
    download_ready: bool = False
    xlsx_ready: bool = False
    callback_url: str | None = None


class BulkPreviewRow(BaseModel):
    email: str
    status: str
    confidence: str = ""
    score: float = 0
    sub_status: str = ""
    reason: str = ""
    did_you_mean: str = ""


class BulkPreviewResponse(BaseModel):
    job_id: str
    status: str
    total: int
    rows: list[BulkPreviewRow]


class HistoryItem(BaseModel):
    id: int
    email: str
    normalized_email: str | None
    status: str
    score: float
    risk: str
    syntax_valid: bool
    domain_valid: bool
    mx_valid: bool
    disposable: bool
    role_based: bool
    smtp_status: str
    catch_all: bool | None
    reason: str | None
    created_at: datetime


class HistoryResponse(BaseModel):
    items: list[HistoryItem]
    total: int
    page: int
    page_size: int


class StatsResponse(BaseModel):
    total_verified: int
    valid_count: int
    invalid_count: int
    risky_count: int
    unknown_count: int
    valid_percent: float
    invalid_percent: float
    risky_percent: float
    unknown_percent: float
    list_health_score: float = 0
    list_health_label: str = "unknown"
    recent: list[HistoryItem]
    activity: list[dict[str, Any]]


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str = "1.2.0"
    smtp_check_enabled: bool
    environment: str
    database: str = "unknown"
    database_ok: bool = True


EnterpriseVolume = Literal["2.25M-5M", "5M-10M", "10M-25M", "25M+", "not_sure"]


class EnterpriseInquiryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    email: EmailStr
    company: str = Field(..., min_length=1, max_length=160)
    monthly_volume: EnterpriseVolume
    message: str | None = Field(default=None, max_length=2000)

    @field_validator("name", "company")
    @classmethod
    def _strip_required(cls, v: str) -> str:
        # Collapse whitespace: no line breaks can reach the notification email's subject
        v = " ".join(v.split())
        if not v:
            raise ValueError("This field is required")
        return v

    @field_validator("message")
    @classmethod
    def _strip_message(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        return v or None


class EnterpriseInquiryResponse(BaseModel):
    id: int
    message: str


class EnterpriseInquiryItem(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    user_id: int
    name: str
    email: str
    company: str
    monthly_volume: EnterpriseVolume
    message: str | None = None
    created_at: datetime


class EnterpriseInquiryListResponse(BaseModel):
    items: list[EnterpriseInquiryItem]
    total: int
