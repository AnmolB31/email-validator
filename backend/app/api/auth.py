from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.deps import get_current_user
from app.models import AuthSession, User
from app.schemas import (
    AuthConfigResponse,
    ForgotPasswordRequest,
    GoogleAuthRequest,
    LoginRequest,
    MessageResponse,
    RegisterRequest,
    ResetPasswordRequest,
    ResetTokenRequest,
    TokenResponse,
    UserPublic,
)
from app.services.account_validation import (
    assert_unique_email,
    assert_unique_username,
    generate_unique_username,
    validate_full_name,
)
from app.services.credits import ensure_wallet_for_new_user
from app.services.email_verification import (
    MailDeliveryError,
    mark_verified,
    send_verification_email,
    verify_email_token,
)
from app.services.google_auth import GoogleAuthError, verify_google_id_token
from app.services.password_reset import (
    check_reset_token,
    request_password_reset,
    reset_password,
)
from app.services.security import (
    create_access_token,
    hash_password,
    new_session_ids,
    verify_password,
)
from app.services.users_public import user_to_public

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _client_meta(request: Request) -> tuple[str | None, str | None]:
    # Forwarding headers are client-controlled unless a trusted proxy sets them.
    # Same rule as the rate limiter: only read them with TRUST_PROXY_HEADERS=true,
    # and then use the right-most hop (the address our own proxy saw).
    ip: str | None = None
    if get_settings().trust_proxy_headers:
        real_ip = (request.headers.get("x-real-ip") or "").strip()
        forwarded = request.headers.get("x-forwarded-for") or ""
        ip = real_ip or (forwarded.split(",")[-1].strip() if forwarded else None)
    if not ip and request.client:
        ip = request.client.host
    ua = (request.headers.get("user-agent") or "")[:255] or None
    return (ip[:64] if ip else None), ua


def _issue_session(db: Session, user: User, request: Request) -> TokenResponse:
    settings = get_settings()
    session_id, jti = new_session_ids()
    now = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=settings.jwt_expire_minutes)
    ip, ua = _client_meta(request)

    session = AuthSession(
        id=session_id,
        user_id=user.id,
        jti=jti,
        created_at=now,
        expires_at=expires,
        ip_address=ip,
        user_agent=ua,
    )
    db.add(session)
    db.commit()

    token = create_access_token(
        user_id=user.id,
        email=user.email,
        role=user.role,
        session_id=session_id,
        jti=jti,
    )
    return TokenResponse(
        access_token=token,
        user=user_to_public(user),
        session_id=session_id,
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    email = payload.email  # already normalized by schema validator
    username = payload.username
    full_name = payload.full_name
    assert_unique_email(db, email)
    assert_unique_username(db, username)

    user = User(
        email=email,
        username=username,
        full_name=full_name,
        password_hash=hash_password(payload.password),
        role="user",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    ensure_wallet_for_new_user(db, user, is_seed_admin=False)
    if get_settings().require_email_verification:
        send_verification_email(db, user, respect_cooldown=False)
    else:
        mark_verified(db, user)
    return _issue_session(db, user, request)


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is disabled")
    return _issue_session(db, user, request)


@router.get("/me", response_model=UserPublic)
def me(user: User = Depends(get_current_user)) -> UserPublic:
    return user_to_public(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    session_id = getattr(request.state, "auth_session_id", None)
    if not session_id:
        return
    session = (
        db.query(AuthSession)
        .filter(AuthSession.id == session_id, AuthSession.user_id == user.id)
        .first()
    )
    if session and session.revoked_at is None:
        session.revoked_at = datetime.now(timezone.utc)
        db.commit()


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_all(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    now = datetime.now(timezone.utc)
    sessions = (
        db.query(AuthSession)
        .filter(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .all()
    )
    for session in sessions:
        session.revoked_at = now
    db.commit()


# ---------------------------------------------------------------------------
# Sign in with Google
# ---------------------------------------------------------------------------

GOOGLE_ONLY_PASSWORD_HASH = "!google-sign-in-only"


@router.get("/config", response_model=AuthConfigResponse)
def auth_config() -> AuthConfigResponse:
    """Public sign-in options for the login page."""
    settings = get_settings()
    return AuthConfigResponse(
        google_client_id=settings.google_client_id.strip() or None,
        password_reset_enabled=True,
    )


@router.post("/google", response_model=TokenResponse)
def google_sign_in(
    payload: GoogleAuthRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Sign in or sign up with a Google ID token (Google Identity Services)."""
    try:
        identity = verify_google_id_token(payload.credential)
    except GoogleAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    notice: str | None = None
    user = db.query(User).filter(User.google_sub == identity.sub).first()
    if user is None:
        user = db.query(User).filter(func.lower(User.email) == identity.email).first()
        if user is not None:
            if user.google_sub and user.google_sub != identity.sub:
                raise HTTPException(
                    status_code=409,
                    detail="This email is already linked to a different Google account",
                )
            # Link. If the address was never verified, whoever registered it
            # first may not be its owner: their password must stop working
            # now that Google has proven who owns the address.
            now = datetime.now(timezone.utc)
            had_password = not (user.password_hash or "").startswith("!")
            was_verified = user.email_verified_at is not None
            user.google_sub = identity.sub
            mark_verified(db, user, commit=False)
            if had_password and not was_verified:
                user.password_hash = GOOGLE_ONLY_PASSWORD_HASH
                db.query(AuthSession).filter(
                    AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)
                ).update({AuthSession.revoked_at: now}, synchronize_session=False)
                notice = (
                    "Your account is now linked to Google. For security, your previous "
                    "password was turned off — use “Forgot password” if you want one again."
                )
            db.commit()
            db.refresh(user)
        else:
            full_name = identity.name
            try:
                full_name = validate_full_name(full_name)
            except ValueError:
                full_name = (full_name or identity.email.split("@")[0])[:120]
            user = User(
                email=identity.email,
                username=generate_unique_username(db, identity.email.split("@")[0]),
                full_name=full_name,
                password_hash=GOOGLE_ONLY_PASSWORD_HASH,
                role="user",
                is_active=True,
                google_sub=identity.sub,
                email_verified_at=datetime.now(timezone.utc),
            )
            db.add(user)
            try:
                db.commit()
            except IntegrityError:
                # Two simultaneous first sign-ins: the other request created it
                db.rollback()
                user = db.query(User).filter(User.google_sub == identity.sub).first()
                if user is None:
                    raise HTTPException(status_code=409, detail="Please try again") from None
            else:
                db.refresh(user)
                ensure_wallet_for_new_user(db, user, is_seed_admin=False)

    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is disabled")
    response = _issue_session(db, user, request)
    response.notice = notice
    return response


# ---------------------------------------------------------------------------
# Forgot / reset password
# ---------------------------------------------------------------------------

FORGOT_MESSAGE = (
    "If an account exists for that email, we've sent a link to reset the password. "
    "Check your inbox and spam folder."
)


@router.post("/forgot-password", response_model=MessageResponse)
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> MessageResponse:
    # Same answer whether or not the account exists (no account enumeration)
    ip, _ = _client_meta(request)
    request_password_reset(db, str(payload.email), ip=ip)
    return MessageResponse(message=FORGOT_MESSAGE)


@router.post("/reset-password/verify", response_model=MessageResponse)
def verify_reset_token(
    payload: ResetTokenRequest,
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Lets the reset page say 'link expired' before the user types a password."""
    check_reset_token(db, payload.token)
    return MessageResponse(message="Reset link is valid")


@router.post("/reset-password", response_model=MessageResponse)
def reset_password_endpoint(
    payload: ResetPasswordRequest,
    db: Session = Depends(get_db),
) -> MessageResponse:
    reset_password(db, payload.token, payload.password)
    return MessageResponse(message="Your password has been reset. Sign in with your new password.")


# ---------------------------------------------------------------------------
# Email verification
# ---------------------------------------------------------------------------


@router.post("/verify-email", response_model=UserPublic)
def verify_email(
    payload: ResetTokenRequest,
    db: Session = Depends(get_db),
) -> UserPublic:
    """Confirm an address from the emailed link (works without being signed in)."""
    return user_to_public(verify_email_token(db, payload.token))


@router.post("/resend-verification", response_model=MessageResponse)
def resend_verification(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    if user.email_verified_at is not None:
        return MessageResponse(message="Your email address is already verified.")
    try:
        sent = send_verification_email(db, user, wait=True)
    except MailDeliveryError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="We could not send the email right now. Please try again in a few minutes.",
        )
    if sent is None:
        cooldown = get_settings().email_verification_cooldown_seconds
        raise HTTPException(
            status_code=429,
            detail=f"A link was sent less than {cooldown} seconds ago. Check your inbox and spam folder.",
        )
    return MessageResponse(message=f"We sent a new verification link to {user.email}.")
