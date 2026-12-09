"""FastAPI dependencies for authentication, sessions, and RBAC."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AuthSession, User
from app.services.auth_cookie import COOKIE_NAME, CSRF_HEADER, SAFE_METHODS
from app.services.api_keys import authenticate_api_key, looks_like_api_key
from app.services.security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    # API keys: `X-API-Key: vm_live_…` or `Authorization: Bearer vm_live_…`
    api_key = request.headers.get("x-api-key")
    if not api_key and credentials is not None and looks_like_api_key(credentials.credentials):
        api_key = credentials.credentials
    if api_key:
        key_user = authenticate_api_key(db, api_key)
        if key_user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or revoked API key",
            )
        request.state.auth_session_id = None
        request.state.auth_jti = None
        request.state.auth_via_api_key = True
        return key_user

    if credentials is not None and credentials.scheme.lower() == "bearer":
        token = credentials.credentials
    else:
        # The browser app's HttpOnly session cookie
        token = request.cookies.get(COOKIE_NAME) or ""
        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Not authenticated",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if request.method not in SAFE_METHODS and not request.headers.get(CSRF_HEADER):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Request blocked: missing X-Requested-With header",
            )
    try:
        payload = decode_access_token(token)
        user_id = int(payload.get("sub", "0"))
        session_id = str(payload.get("sid") or "")
        jti = str(payload.get("jti") or "")
    except (InvalidTokenError, ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    if not session_id or not jti:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session required — please sign in again",
            headers={"WWW-Authenticate": "Bearer"},
        )

    session = (
        db.query(AuthSession)
        .filter(AuthSession.id == session_id, AuthSession.jti == jti)
        .first()
    )
    now = datetime.now(timezone.utc)

    def _aware(dt: datetime) -> datetime:
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)

    if (
        session is None
        or session.revoked_at is not None
        or _aware(session.expires_at) < now
        or session.user_id != user_id
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.query(User).filter(User.id == user_id).first()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Attach session id for logout handlers
    request.state.auth_session_id = session.id
    request.state.auth_jti = jti
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    return user


def require_end_user(user: User = Depends(get_current_user)) -> User:
    """Product consumers only — admins are providers and cannot run services."""
    from app.services.email_verification import assert_email_verified
    from app.services.service_access import assert_not_admin_consumer

    assert_not_admin_consumer(user)
    assert_email_verified(user)
    return user


def require_service(service_key: str):
    """End-user with an explicit grant for this product service."""

    def _checker(user: User = Depends(get_current_user)) -> User:
        from app.services.email_verification import assert_email_verified
        from app.services.service_access import assert_service_allowed

        assert_service_allowed(user, service_key)
        assert_email_verified(user)
        return user

    return _checker


def require_roles(*roles: str):
    def _checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of roles: {', '.join(roles)}",
            )
        return user

    return _checker
