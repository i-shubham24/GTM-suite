"""Subdomain-safe session cookie & API-key authentication for the Approval Desk."""

from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pydantic import BaseModel
from sqlalchemy.orm import Session

from core.config import get_settings
from core.db.connection import get_db
from core.db.models import PartnerAccount

SESSION_COOKIE = "gtm_session"
SESSION_SALT = "gtm-dashboard-session"
PARTNER_SESSION_COOKIE = "gtm_partner_session"
PARTNER_SESSION_SALT = "gtm-partner-session"
SESSION_MAX_AGE = 7 * 24 * 60 * 60

auth_router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    password: str


def _serializer(salt: str = SESSION_SALT) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().session_secret, salt=salt)


def issue_partner_session(response: Response, partner: PartnerAccount) -> None:
    settings = get_settings()
    token = _serializer(PARTNER_SESSION_SALT).dumps({"partner_id": partner.id, "code": partner.partner_code})
    response.set_cookie(
        key=PARTNER_SESSION_COOKIE,
        value=token,
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=settings.environment == "production",
    )


def clear_partner_session(response: Response) -> None:
    response.delete_cookie(PARTNER_SESSION_COOKIE)


def get_optional_partner(request: Request, db: Session = Depends(get_db)) -> PartnerAccount | None:
    token = request.cookies.get(PARTNER_SESSION_COOKIE, "")
    if not token:
        return None
    try:
        data = _serializer(PARTNER_SESSION_SALT).loads(token, max_age=SESSION_MAX_AGE)
        partner_id = int(data.get("partner_id", 0))
    except (BadSignature, SignatureExpired, ValueError, TypeError):
        return None
    partner = db.get(PartnerAccount, partner_id)
    if partner is None or not partner.active:
        return None
    return partner


def require_partner(request: Request, db: Session = Depends(get_db)) -> PartnerAccount:
    """Authenticate scoped Agency Partner Portal sessions (strictly isolated from admin auth)."""
    partner = get_optional_partner(request, db)
    if partner is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Partner authentication required.",
        )
    return partner


def require_auth(request: Request) -> str:
    """Validate session cookie or X-API-Key when `AUTH_ENABLED=true`."""
    settings = get_settings()
    if not settings.auth_enabled:
        return "local-operator"

    api_key = request.headers.get("X-API-Key", "")
    if api_key and hmac.compare_digest(api_key, settings.dashboard_admin_password):
        return "api-operator"

    token = request.cookies.get(SESSION_COOKIE, "")
    if token:
        try:
            data = _serializer().loads(token, max_age=SESSION_MAX_AGE)
            if isinstance(data, dict) and data.get("user"):
                return str(data["user"])
        except (BadSignature, SignatureExpired):
            pass

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required. Sign in at /api/auth/login.",
    )


@auth_router.get("/me")
def get_auth_state(request: Request) -> dict:
    settings = get_settings()
    if not settings.auth_enabled:
        return {"authenticated": True, "auth_enabled": False, "user": "local-operator"}
    try:
        user = require_auth(request)
        return {"authenticated": True, "auth_enabled": True, "user": user}
    except HTTPException:
        return {"authenticated": False, "auth_enabled": True, "user": None}


@auth_router.post("/login")
def login(payload: LoginRequest, response: Response) -> dict:
    settings = get_settings()
    if not hmac.compare_digest(payload.password, settings.dashboard_admin_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid password.")
    token = _serializer().dumps({"user": "admin"})
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=settings.environment == "production",
    )
    return {"authenticated": True, "user": "admin"}


@auth_router.post("/logout")
def logout(response: Response, _user: str = Depends(require_auth)) -> dict:
    response.delete_cookie(SESSION_COOKIE)
    return {"authenticated": False}
