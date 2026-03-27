from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import verify_password
from app.dependencies import add_flash, get_current_user_optional, get_db, login_redirect, render_template, verify_csrf
from app.models import User
from app.services.rate_limit import login_limiter


router = APIRouter(tags=["auth"])


@router.get("/login")
def login_page(request: Request, current_user: User | None = Depends(get_current_user_optional)):
    if current_user:
        return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    return render_template(request, "login.html", {"page_title": "Login", "current_user": current_user})


@router.post("/login")
async def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
    _csrf: None = Depends(verify_csrf),
):
    client_ip = request.client.host if request.client else "unknown"
    if not login_limiter.is_allowed(client_ip):
        add_flash(request, "error", "Zu viele Anmeldeversuche. Bitte warten.")
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
    user = db.scalar(select(User).where(User.username == username.strip().lower()))
    if not user or not user.is_active or not verify_password(password, user.password_hash):
        login_limiter.record_attempt(client_ip)
        add_flash(request, "error", "Login fehlgeschlagen.")
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
    login_limiter.reset(client_ip)
    request.session["user_id"] = user.id
    add_flash(request, "success", f"Willkommen, {user.full_name}.")
    return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/logout")
async def logout(
    request: Request,
    _csrf: None = Depends(verify_csrf),
):
    request.session.clear()
    return login_redirect()
