import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import (
    account,
    admin,
    auth,
    bulk,
    credits,
    history,
    newsletter,
    profile,
    services,
    stats,
    verify,
    webhooks,
)
from app.services import geoip, retention
from app.config import get_settings, validate_production_settings
from app.database import check_database, database_backend_label, init_db
from app.middleware import RateLimitMiddleware, RequestContextMiddleware
from app.schemas import HealthResponse
from app.services.disposable_check import _load_disposable_domains
from app.services.role_check import _load_role_prefixes

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("vali-mail")


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    problems = validate_production_settings(settings)
    for problem in problems:
        logger.warning("Config: %s", problem)
    fatal = [p for p in problems if not p.startswith("WARNING")]
    if fatal:
        raise RuntimeError(
            "Refusing to start in production with unsafe settings: " + "; ".join(fatal)
        )
    init_db()
    disposable_count = len(_load_disposable_domains())
    role_count = len(_load_role_prefixes())
    logger.info(
        "Vali-Mail startup complete (env=%s, version=%s, disposable=%s, roles=%s, smtp=%s)",
        settings.app_env,
        settings.app_version,
        disposable_count,
        role_count,
        settings.smtp_check_enabled,
    )
    # Pick up bulk jobs interrupted by a restart/deploy
    bulk.resume_interrupted_jobs()
    retention.start_retention_worker()
    geoip.start_geoip_worker()
    yield
    retention.stop_retention_worker()
    geoip.stop_geoip_worker()
    logger.info("Vali-Mail shutdown")


settings = get_settings()

app = FastAPI(
    title="Vali-Mail",
    description=(
        "Vali-Mail email validation API. Multi-signal checks: syntax, DNS/MX, disposable, "
        "role, best-effort SMTP, catch-all, enrichment metadata, and explainable scoring. "
        "Local/production-style deployment without paid mailbox APIs."
    ),
    version=settings.app_version,
    lifespan=lifespan,
)

allowed_origins = {settings.frontend_origin.rstrip("/")}
if not settings.is_production:
    allowed_origins |= {"http://localhost:5173", "http://127.0.0.1:5173"}
if settings.frontend_origins.strip():
    for origin in settings.frontend_origins.split(","):
        cleaned = origin.strip().rstrip("/")
        if cleaned:
            allowed_origins.add(cleaned)

app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(allowed_origins),
    allow_origin_regex=(
        None
        if settings.is_production
        else r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$"
    ),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "X-Response-Time-ms", "Retry-After"],
)
app.add_middleware(
    RateLimitMiddleware,
    limit=settings.rate_limit_per_minute,
    window=60,
    trust_proxy=settings.trust_proxy_headers,
)
app.add_middleware(RequestContextMiddleware)

app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(credits.router)
app.include_router(verify.router)
app.include_router(bulk.router)
app.include_router(history.router)
app.include_router(stats.router)
app.include_router(services.router)
app.include_router(webhooks.router)
app.include_router(account.router)
app.include_router(profile.router)
app.include_router(newsletter.router)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_: Request, exc: RequestValidationError):
    messages = []
    for err in exc.errors():
        loc = ".".join(str(x) for x in err.get("loc", []) if x != "body")
        msg = err.get("msg", "Invalid input")
        messages.append(f"{loc}: {msg}" if loc else msg)
    if not messages:
        detail: str | list[str] = "Invalid request"
    elif len(messages) == 1:
        detail = messages[0]
    else:
        detail = messages
    return JSONResponse(
        status_code=422,
        content={"detail": detail},
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(_: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", "-")
    logger.exception("Unhandled error request_id=%s type=%s", request_id, type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={
            "detail": "An unexpected server error occurred",
            "request_id": request_id,
        },
    )


@app.get("/health", response_model=HealthResponse, tags=["health"])
def health() -> HealthResponse:
    db_probe = check_database()
    healthy = bool(db_probe.get("ok"))
    return HealthResponse(
        status="healthy" if healthy else "degraded",
        service="vali-mail",
        version=settings.app_version,
        smtp_check_enabled=settings.smtp_check_enabled,
        environment=settings.app_env,
        database=database_backend_label(),
        database_ok=healthy,
    )


@app.get("/", tags=["health"])
def root():
    return {
        "service": "vali-mail",
        "name": settings.app_name,
        "version": settings.app_version,
        "docs": "/docs",
        "health": "/health",
    }
