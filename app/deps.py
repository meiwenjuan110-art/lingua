"""Shared FastAPI dependencies: current user and admin authorization."""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.services import auth_service

COOKIE_NAME = "lingua_session"


def token_from_headers(headers, query_params=None, allow_query: bool = False) -> str | None:
    auth = headers.get("authorization") or headers.get("Authorization") or ""
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
        if token:
            return token
    cookie = headers.get("cookie") or ""
    if cookie:
        for part in cookie.split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE_NAME and value:
                return value
    if allow_query and query_params is not None:
        token = query_params.get("access_token")
        if token:
            return str(token)
    return None


def extract_request_token(request: Request, *, allow_query: bool = False) -> str | None:
    return token_from_headers(request.headers, request.query_params, allow_query=allow_query)


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = extract_request_token(request)
    if not token:
        raise HTTPException(401, "请先登录", headers={"WWW-Authenticate": "Bearer"})
    user = auth_service.user_from_token(db, token)
    if user is None:
        raise HTTPException(401, "登录已失效，请重新登录", headers={"WWW-Authenticate": "Bearer"})
    return user


def get_optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    """Resolve the signed-in user when a valid session exists; anonymous visitors get ``None``.

    Used by endpoints that must work without login (e.g. public share tracking) but still want to
    attribute the action to a user when a token/cookie is present. Never raises 401.
    """
    token = extract_request_token(request)
    if not token:
        return None
    return auth_service.user_from_token(db, token)


def require_admin(user: User = Depends(get_current_user)) -> User:
    if (user.role or "user") != "admin":
        raise HTTPException(403, "需要管理员权限")
    return user
