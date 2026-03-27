from __future__ import annotations

from collections.abc import Generator
from typing import Any

from fastapi import Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.auth import new_csrf_token
from app.models import User


def get_db(request: Request) -> Generator[Session, None, None]:
    session_factory = request.app.state.session_factory
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


def get_current_user_optional(request: Request, db: Session = Depends(get_db)) -> User | None:
    user_id = request.session.get("user_id")
    if not user_id:
        return None
    user = db.get(User, int(user_id))
    if not user or not user.is_active:
        request.session.clear()
        return None
    return user


def get_current_user(user: User | None = Depends(get_current_user_optional)) -> User:
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role.value != "ADMIN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required")
    return user


def require_schedule_manager(user: User = Depends(get_current_user)) -> User:
    if user.role.value == "ADMIN" or user.can_manage_schedules:
        return user
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Schedule management not permitted")


def ensure_csrf_token(request: Request) -> str:
    token = request.session.get("csrf_token")
    if not token:
        token = new_csrf_token()
        request.session["csrf_token"] = token
    return token


async def verify_csrf(request: Request) -> None:
    token = ensure_csrf_token(request)
    submitted = request.headers.get("x-csrf-token")
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and not submitted:
        form = await request.form()
        submitted = form.get("csrf_token")
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and submitted != token:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="CSRF validation failed")


def add_flash(request: Request, level: str, message: str) -> None:
    flashes = request.session.setdefault("flashes", [])
    flashes.append({"level": level, "message": message})
    request.session["flashes"] = flashes


def pop_flashes(request: Request) -> list[dict[str, str]]:
    flashes = request.session.pop("flashes", [])
    return list(flashes)


def render_template(request: Request, name: str, context: dict[str, Any], status_code: int = 200):
    templates = request.app.state.templates
    base_context = {
        "request": request,
        "current_user": context.get("current_user", getattr(request.state, "current_user", None)),
        "csrf_token": ensure_csrf_token(request),
        "flashes": pop_flashes(request),
        "internet_state_on": "INTERNET_ON",
        "internet_state_off": "INTERNET_OFF",
    }
    base_context.update(context)
    return templates.TemplateResponse(request, name, base_context, status_code=status_code)


def login_redirect() -> RedirectResponse:
    return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
