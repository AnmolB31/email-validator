from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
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
    MfaChallengeResponse,
    MfaCodeRequest,
    MfaRecoveryCodesResponse,
    MfaSetupResponse,
    MfaVerifyRequest,
    RegisterRequest,
    ResetPasswordRequest,
    ResetTokenRequest,
    TokenResponse,
    UserPublic,
)
from app.services import login_guard, mfa
from app.services.account_events import record_event
from app.services.auth_cookie import clear_session_cookie, set_session_cookie
from app.services.captcha import captcha_site_key, verify_captcha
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
    burn_password_check,
    create_access_token,
    hash_password,
    new_session_ids,
    password_needs_rehash,
    verify_password,
)
from app.services.request_meta import client_meta as _client_meta
from app.services.users_public import user_to_public

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _issue_session(
    db: Session, user: User, request: Request, response: Response | None = None
) -> TokenResponse:
    settings = get_settings()
    session_id, jti = new_session_ids()
    now = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=settings.jwt_expire_minutes)
    ip, ua = _client_meta(request)

    user.last_login_at = now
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
    if response is not None:
        set_session_cookie(response, request, token)
    return TokenResponse(
        access_token=token,
        user=user_to_public(user),
        session_id=session_id,
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    verify_captcha(payload.captcha_token, _client_meta(request)[0])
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
    db.flush()
    record_event(db, user, "signup", detail="Email and password", request=request)
    db.commit()
    db.refresh(user)
    ensure_wallet_for_new_user(db, user, is_seed_admin=False)
    if get_settings().require_email_verification:
        send_verification_email(db, user, respect_cooldown=False)
    else:
        mark_verified(db, user)
    return _issue_session(db, user, request, response)


def _start_session_or_challenge(
    db: Session, user: User, request: Request, response: Response
) -> TokenResponse | MfaChallengeResponse:
    """The password (or Google) step passed: sign in, or ask for the two-step code."""
    if mfa.mfa_enabled(user):
        return MfaChallengeResponse(mfa_token=mfa.create_challenge(user))
    return _issue_session(db, user, request, response)


@router.post("/login", response_model=TokenResponse | MfaChallengeResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    email = payload.email.lower().strip()
    ip, _ = _client_meta(request)
    guard = login_guard.check(db, email, ip)
    if guard.locked_seconds:
        raise HTTPException(
            status_code=429,
            detail=login_guard.wait_message(guard.locked_seconds),
            headers={"Retry-After": str(guard.locked_seconds)},
        )
    if guard.captcha_required and captcha_site_key():
        if not payload.captcha_token:
            return JSONResponse(
                status_code=400,
                content={"detail": "Please confirm you're not a robot, then sign in again.", "captcha_required": True},
            )
        verify_captcha(payload.captcha_token, ip)

    user = db.query(User).filter(User.email == email).first()
    if user is None:
        burn_password_check(payload.password)  # same timing as a real account
    if user is None or not verify_password(payload.password, user.password_hash):
        after = login_guard.record_failure(db, email, ip)
        if after.locked_seconds:
            raise HTTPException(
                status_code=429,
                detail=login_guard.wait_message(after.locked_seconds),
                headers={"Retry-After": str(after.locked_seconds)},
            )
        return JSONResponse(
            status_code=401,
            content={
                "detail": "Invalid email or password",
                "captcha_required": after.captcha_required and bool(captcha_site_key()),
            },
        )
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is disabled")
    login_guard.clear(db, email)
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)  # bcrypt -> Argon2id
        db.commit()
    return _start_session_or_challenge(db, user, request, response)


@router.post("/mfa/verify", response_model=TokenResponse)
def mfa_verify(
    payload: MfaVerifyRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Second sign-in step: a code from the authenticator app, or a recovery code."""
    user_id, fingerprint = mfa.read_challenge(payload.mfa_token)
    user = db.query(User).filter(User.id == user_id).first()
    if user is None or not user.is_active or not mfa.mfa_enabled(user) or not mfa.challenge_matches(user, fingerprint):
        raise HTTPException(status_code=401, detail=mfa.EXPIRED)
    locked = login_guard.mfa_locked_seconds(db, user.id)
    if locked:
        minutes = max(1, -(-locked // 60))
        raise HTTPException(
            status_code=429,
            detail=f"Too many wrong codes. Try again in {minutes} minute{'s' if minutes != 1 else ''}.",
            headers={"Retry-After": str(locked)},
        )
    if not mfa.check_code(user, payload.code):
        db.rollback()
        login_guard.record_mfa_failure(db, user.id)
        raise HTTPException(status_code=401, detail="That code didn't work. Check your authenticator app and try again.")
    db.commit()
    login_guard.clear_mfa(db, user.id)
    return _issue_session(db, user, request, response)


@router.post("/mfa/setup", response_model=MfaSetupResponse)
def mfa_setup(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> MfaSetupResponse:
    """Start turning on two-step sign-in: a new secret for the authenticator app.
    Nothing changes for sign-in until /mfa/enable confirms a code from it."""
    if mfa.mfa_enabled(user):
        raise HTTPException(status_code=400, detail="Two-step sign-in is already on.")
    secret = mfa.new_secret()
    mfa.set_user_secret(user, secret)
    db.commit()
    uri, qr = mfa.setup_details(user, secret)
    return MfaSetupResponse(secret=secret, otpauth_uri=uri, qr_svg=qr)


@router.post("/mfa/enable", response_model=MfaRecoveryCodesResponse)
def mfa_enable(
    payload: MfaCodeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MfaRecoveryCodesResponse:
    if mfa.mfa_enabled(user):
        raise HTTPException(status_code=400, detail="Two-step sign-in is already on.")
    secret = mfa.user_secret(user)
    step = mfa.matching_step(secret, "".join(payload.code.split())) if secret else None
    if step is None:
        raise HTTPException(status_code=400, detail="That code didn't match. Check the time on your phone and try the newest code.")
    user.mfa_enabled_at = datetime.now(timezone.utc)
    user.mfa_last_step = step
    codes = mfa.new_recovery_codes(user)
    db.commit()
    return MfaRecoveryCodesResponse(recovery_codes=codes)


@router.post("/mfa/recovery-codes", response_model=MfaRecoveryCodesResponse)
def mfa_new_recovery_codes(
    payload: MfaCodeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MfaRecoveryCodesResponse:
    """New recovery codes (the old ones stop working). Needs a current code."""
    if not mfa.mfa_enabled(user):
        raise HTTPException(status_code=400, detail="Two-step sign-in is off.")
    if not mfa.check_code(user, payload.code):
        db.rollback()
        raise HTTPException(status_code=400, detail="That code didn't work. Check your authenticator app and try again.")
    codes = mfa.new_recovery_codes(user)
    db.commit()
    return MfaRecoveryCodesResponse(recovery_codes=codes)


@router.post("/mfa/disable", response_model=UserPublic)
def mfa_disable(
    payload: MfaCodeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserPublic:
    """Turn two-step sign-in off. Needs a current code or a recovery code, so a
    stolen session alone can't remove it."""
    if not mfa.mfa_enabled(user):
        raise HTTPException(status_code=400, detail="Two-step sign-in is already off.")
    if not mfa.check_code(user, payload.code):
        db.rollback()
        raise HTTPException(status_code=400, detail="That code didn't work. Check your authenticator app and try again.")
    mfa.disable(user)
    db.commit()
    db.refresh(user)
    return user_to_public(user)


@router.get("/me", response_model=UserPublic)
def me(user: User = Depends(get_current_user)) -> UserPublic:
    return user_to_public(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    clear_session_cookie(response, request)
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
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    clear_session_cookie(response, request)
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
        turnstile_site_key=captcha_site_key(),
    )


@router.post("/google", response_model=TokenResponse | MfaChallengeResponse)
def google_sign_in(
    payload: GoogleAuthRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Sign in or sign up with a Google ID token (Google Identity Services)."""
    try:
        identity = verify_google_id_token(payload.credential)
    except GoogleAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    notice: str | None = None
    user = db.query(User).filter(User.google_sub == identity.sub).first()
    if user is None:
        user = db.query(User).filter(User.email == identity.email.lower()).first()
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
            record_event(db, user, "google_linked", request=request)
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
                db.flush()
                record_event(db, user, "signup", detail="Google", request=request)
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
    result = _start_session_or_challenge(db, user, request, response)
    if isinstance(result, TokenResponse):
        result.notice = notice
    return result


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
    verify_captcha(payload.captcha_token, ip)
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
    request: Request,
    db: Session = Depends(get_db),
) -> MessageResponse:
    user = reset_password(db, payload.token, payload.password, request=request)
    login_guard.clear(db, user.email)  # a paused sign-in ends with the new password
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
