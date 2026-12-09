"""The sign-in session as an HttpOnly cookie, out of reach of page scripts.

Set on every sign-in. The browser app uses it when the API is on the same site
(e.g. Caddy on Hostinger); a frontend on another site (Netlify + Render) keeps
sending the token in the Authorization header, as API clients do.
"""

from __future__ import annotations

from fastapi import Request, Response

from app.config import get_settings

COOKIE_NAME = "vm_session"
COOKIE_PATH = "/api"
# Browsers never let another site add a custom header without a CORS preflight,
# which only our own origins pass: requiring it on cookie-signed writes stops CSRF.
CSRF_HEADER = "x-requested-with"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _secure(request: Request) -> bool:
    if get_settings().is_production or request.url.scheme == "https":
        return True
    return get_settings().trust_proxy_headers and request.headers.get("x-forwarded-proto") == "https"


def set_session_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=get_settings().jwt_expire_minutes * 60,
        path=COOKIE_PATH,
        secure=_secure(request),
        httponly=True,
        samesite="lax",
    )


def clear_session_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        COOKIE_NAME, path=COOKIE_PATH, secure=_secure(request), httponly=True, samesite="lax"
    )
