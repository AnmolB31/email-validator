"""Verify Google Identity Services ID tokens (Sign in with Google).

The browser gets a signed ID token (JWT) from Google and posts it to
/api/v1/auth/google. We verify it locally against Google's published keys:

* signature (RS256, key from https://www.googleapis.com/oauth2/v3/certs)
* ``aud`` == our GOOGLE_CLIENT_ID (a token minted for another app is rejected)
* ``iss`` is accounts.google.com
* ``exp`` / ``iat`` are valid
* ``email_verified`` is true (Google owns the proof the user controls the email)
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

import jwt
from jwt import PyJWKClient

from app.config import get_settings

GOOGLE_CERTS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}

_jwk_client: PyJWKClient | None = None
_jwk_lock = threading.Lock()


class GoogleAuthError(ValueError):
    pass


@dataclass(frozen=True)
class GoogleIdentity:
    sub: str
    email: str
    name: str
    picture: str | None = None


def _client() -> PyJWKClient:
    global _jwk_client
    with _jwk_lock:
        if _jwk_client is None:
            # Google rotates keys roughly weekly; cache them for an hour.
            _jwk_client = PyJWKClient(GOOGLE_CERTS_URL, cache_keys=True, lifespan=3600, timeout=10)
        return _jwk_client


def verify_google_id_token(credential: str) -> GoogleIdentity:
    client_id = get_settings().google_client_id.strip()
    if not client_id:
        raise GoogleAuthError("Google sign-in is not configured on this server")
    if not credential or credential.count(".") != 2:
        raise GoogleAuthError("Invalid Google credential")

    try:
        signing_key = _client().get_signing_key_from_jwt(credential)
        claims = jwt.decode(
            credential,
            signing_key.key,
            algorithms=["RS256"],
            audience=client_id,
            leeway=30,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except jwt.PyJWKClientError as exc:
        raise GoogleAuthError("Could not reach Google to verify the sign-in; try again") from exc
    except jwt.ExpiredSignatureError as exc:
        raise GoogleAuthError("Google sign-in expired; please try again") from exc
    except jwt.InvalidTokenError as exc:
        raise GoogleAuthError("Invalid Google credential") from exc

    return identity_from_claims(claims)


def identity_from_claims(claims: dict) -> GoogleIdentity:
    if claims.get("iss") not in GOOGLE_ISSUERS:
        raise GoogleAuthError("Invalid Google credential issuer")
    email = str(claims.get("email") or "").strip().lower()
    if not email:
        raise GoogleAuthError("Your Google account did not share an email address")
    verified = claims.get("email_verified")
    if verified is not True and str(verified).lower() != "true":
        raise GoogleAuthError("Your Google email address is not verified")
    sub = str(claims.get("sub") or "").strip()
    if not sub:
        raise GoogleAuthError("Invalid Google credential")
    name = " ".join(str(claims.get("name") or "").split())[:120]
    return GoogleIdentity(sub=sub, email=email, name=name, picture=claims.get("picture"))
