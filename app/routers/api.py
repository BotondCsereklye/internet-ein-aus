from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth import verify_password
from app.dependencies import get_current_user, get_db
from app.enums import UserRole
from app.models import AuditLog, Classroom, User, WhitelistTemplate
from app.schemas import (
    AuditEntryResponse,
    ClassroomSummary,
    LoginRequest,
    ScheduleRuleRequest,
    ToggleRequest,
    WhitelistEntryRequest,
)
from app.services.operations import (
    add_classroom_whitelist_entry,
    apply_template_to_classroom,
    can_access_classroom,
    create_schedule_rule,
    set_classroom_state,
)
from app.services.rate_limit import api_sync_limiter, login_limiter
from app.services.schedule_logic import ScheduleOverlapError

router = APIRouter(prefix="/api", tags=["api"])


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _require_sync_quota(request: Request, current_user: User) -> None:
    key = f"{current_user.id}:{_client_ip(request)}"
    if not api_sync_limiter.is_allowed(key):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many policy changes")
    api_sync_limiter.record_attempt(key)


@router.post("/auth/login")
def api_login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    client_ip = _client_ip(request)
    if not login_limiter.is_allowed(client_ip):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many login attempts")
    user = db.scalar(select(User).where(User.username == payload.username.strip().lower()))
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        login_limiter.record_attempt(client_ip)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    login_limiter.reset(client_ip)
    request.session["user_id"] = user.id
    return {"message": "ok", "user": {"id": user.id, "username": user.username, "role": user.role.value}}


@router.get("/classrooms", response_model=list[ClassroomSummary])
def api_classrooms(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    if current_user.role == UserRole.ADMIN:
        classrooms = db.scalars(select(Classroom).order_by(Classroom.name)).all()
    else:
        classrooms = db.scalar(
            select(User).where(User.id == current_user.id).options(selectinload(User.assigned_classrooms))
        ).assigned_classrooms
        classrooms = sorted(classrooms, key=lambda classroom: classroom.name)
    return classrooms


@router.post("/classrooms/{classroom_id}/toggle")
def api_toggle_classroom(
    classroom_id: int,
    payload: ToggleRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    classroom = db.scalar(select(Classroom).where(Classroom.id == classroom_id).options(selectinload(Classroom.schedule_rules)))
    if not classroom:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Classroom not found")
    if not can_access_classroom(current_user, classroom):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to classroom")
    _require_sync_quota(request, current_user)
    set_classroom_state(
        db,
        classroom,
        payload.state,
        actor=current_user,
        app_settings=request.app.state.settings,
        source="manual",
    )
    db.commit()
    request.app.state.firewall_sync()
    return {"message": "updated", "state": classroom.internet_state.value}


@router.post("/classrooms/{classroom_id}/whitelist")
def api_add_whitelist(
    classroom_id: int,
    payload: WhitelistEntryRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    classroom = db.scalar(select(Classroom).where(Classroom.id == classroom_id))
    if not classroom:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Classroom not found")
    if not can_access_classroom(current_user, classroom):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to classroom")
    _require_sync_quota(request, current_user)
    entry = add_classroom_whitelist_entry(
        db,
        classroom=classroom,
        actor=current_user,
        value=payload.value,
        comment=payload.comment,
    )
    db.commit()
    request.app.state.firewall_sync()
    return {
        "message": "created",
        "entry_id": entry.id,
        "rule_type": entry.rule_type.value,
        "normalized_target": entry.normalized_target,
        "normalized_host": entry.normalized_host,
    }


@router.post("/classrooms/{classroom_id}/templates/{template_id}")
def api_apply_template(
    classroom_id: int,
    template_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    classroom = db.scalar(select(Classroom).where(Classroom.id == classroom_id).options(selectinload(Classroom.templates)))
    template = db.get(WhitelistTemplate, template_id)
    if not classroom or not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Classroom or template not found")
    if not can_access_classroom(current_user, classroom):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to classroom")
    _require_sync_quota(request, current_user)
    apply_template_to_classroom(db, classroom=classroom, template=template, actor=current_user)
    db.commit()
    request.app.state.firewall_sync()
    return {"message": "applied", "template_id": template.id}


@router.post("/classrooms/{classroom_id}/schedules")
def api_add_schedule(
    classroom_id: int,
    payload: ScheduleRuleRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    classroom = db.scalar(select(Classroom).where(Classroom.id == classroom_id).options(selectinload(Classroom.schedule_rules)))
    if not classroom:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Classroom not found")
    if not can_access_classroom(current_user, classroom):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to classroom")
    if current_user.role != UserRole.ADMIN and not current_user.can_manage_schedules:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Schedule management not permitted")
    try:
        rule = create_schedule_rule(
            db,
            classroom=classroom,
            actor=current_user,
            weekday=payload.weekday,
            start_time=payload.start_time,
            end_time=payload.end_time,
            action=payload.action,
            description=payload.description,
        )
    except ScheduleOverlapError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    db.commit()
    return {"message": "created", "rule_id": rule.id}


@router.get("/audit", response_model=list[AuditEntryResponse])
def api_audit(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    query = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(200)
    if current_user.role != UserRole.ADMIN:
        classroom_ids = [classroom.id for classroom in current_user.assigned_classrooms]
        query = query.where((AuditLog.classroom_id.in_(classroom_ids)) | (AuditLog.actor_user_id == current_user.id))
    return db.scalars(query).all()
