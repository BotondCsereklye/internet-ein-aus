from __future__ import annotations

from datetime import time

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth import PASSWORD_MIN_LENGTH
from app.dependencies import add_flash, get_current_user, get_db, render_template, require_admin, require_schedule_manager, verify_csrf
from app.enums import InternetState, ScheduleAction, UserRole, WhitelistRuleType
from app.models import AuditLog, Classroom, ClassroomWhitelistEntry, ScheduleRule, User, WhitelistTemplate, WhitelistTemplateEntry
from app.services.operations import (
    add_classroom_whitelist_entry,
    add_template_entry,
    apply_template_to_classroom,
    can_access_classroom,
    change_user_password,
    create_or_update_classroom,
    create_or_update_template,
    create_or_update_user,
    create_schedule_rule,
    remove_classroom_whitelist_entry,
    remove_schedule_rule,
    remove_template_entry,
    remove_template_from_classroom,
    save_global_settings,
    set_classroom_state,
)
from app.services.policy import effective_whitelist_hosts, effective_whitelist_rules
from app.services.schedule_logic import WEEKDAY_LABELS
from app.services.scheduler import reschedule_dns_refresh
from app.services.settings import (
    SETTING_DNS_REFRESH_INTERVAL_MINUTES,
    SETTING_INTERNAL_ALLOWED_CIDRS,
    SETTING_SCHEDULE_DEFAULT_STATE,
    get_setting,
)
from app.ui_labels import internet_state_label


router = APIRouter(tags=["ui"])


def classroom_or_404(db: Session, classroom_id: int) -> Classroom:
    stmt = (
        select(Classroom)
        .where(Classroom.id == classroom_id)
        .options(
            selectinload(Classroom.whitelist_entries),
            selectinload(Classroom.templates).selectinload(WhitelistTemplate.entries),
            selectinload(Classroom.schedule_rules),
            selectinload(Classroom.teachers),
        )
    )
    classroom = db.scalar(stmt)
    if not classroom:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Classroom not found")
    return classroom


def teacher_classrooms(user: User, db: Session) -> list[Classroom]:
    if user.role == UserRole.ADMIN:
        return db.scalars(
            select(Classroom)
            .options(selectinload(Classroom.templates), selectinload(Classroom.whitelist_entries))
            .order_by(Classroom.name)
        ).all()
    fresh_user = db.scalar(
        select(User).where(User.id == user.id).options(selectinload(User.assigned_classrooms))
    )
    return sorted(fresh_user.assigned_classrooms, key=lambda classroom: classroom.name)


@router.get("/")
def dashboard(request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    classrooms = teacher_classrooms(current_user, db)
    templates = db.scalars(select(WhitelistTemplate).order_by(WhitelistTemplate.name)).all()
    classroom_stats = {
        "total": len(classrooms),
        "internet_off": sum(1 for classroom in classrooms if classroom.internet_state == InternetState.INTERNET_OFF),
        "manual": sum(1 for classroom in classrooms if classroom.state_source == "manual"),
        "schedule": sum(1 for classroom in classrooms if classroom.state_source == "schedule"),
    }
    return render_template(
        request,
        "dashboard.html",
        {
            "page_title": "Dashboard",
            "classrooms": classrooms,
            "classroom_stats": classroom_stats,
            "templates": templates,
            "weekday_labels": WEEKDAY_LABELS,
            "current_user": current_user,
        },
    )


@router.get("/account")
def account_page(request: Request, current_user: User = Depends(get_current_user)):
    return render_template(
        request,
        "account.html",
        {
            "page_title": "Mein Konto",
            "current_user": current_user,
            "password_min_length": PASSWORD_MIN_LENGTH,
        },
    )


@router.post("/account/password")
async def update_own_password(
    request: Request,
    current_password: str = Form(...),
    new_password: str = Form(...),
    confirm_password: str = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf),
):
    try:
        change_user_password(
            db,
            actor=current_user,
            user=current_user,
            current_password=current_password,
            new_password=new_password,
            confirm_password=confirm_password,
        )
    except ValueError as exc:
        add_flash(request, "error", str(exc))
    else:
        db.commit()
        add_flash(request, "success", "Dein Passwort wurde aktualisiert.")
    return RedirectResponse(url="/account", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/classrooms/{classroom_id}")
def classroom_detail(
    classroom_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    classroom = classroom_or_404(db, classroom_id)
    if not can_access_classroom(current_user, classroom):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to classroom")
    templates = db.scalars(select(WhitelistTemplate).order_by(WhitelistTemplate.name)).all()
    teachers = db.scalars(select(User).where(User.role == UserRole.TEACHER).order_by(User.full_name)).all()
    return render_template(
        request,
        "classroom_detail.html",
        {
            "page_title": classroom.name,
            "classroom": classroom,
            "effective_rules": effective_whitelist_rules(classroom),
            "effective_hosts": effective_whitelist_hosts(classroom),
            "all_templates": templates,
            "all_teachers": teachers,
            "weekday_labels": WEEKDAY_LABELS,
            "current_user": current_user,
        },
    )


@router.post("/classrooms/{classroom_id}/toggle")
async def toggle_classroom(
    classroom_id: int,
    request: Request,
    state: InternetState = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf),
):
    classroom = classroom_or_404(db, classroom_id)
    if not can_access_classroom(current_user, classroom):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to classroom")
    set_classroom_state(
        db,
        classroom,
        state,
        actor=current_user,
        app_settings=request.app.state.settings,
        source="manual",
    )
    db.commit()
    request.app.state.firewall_sync()
    add_flash(request, "success", f"{classroom.name} wurde auf {internet_state_label(state)} gesetzt.")
    return RedirectResponse(url=f"/classrooms/{classroom_id}", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/classrooms/{classroom_id}/whitelist")
async def add_whitelist(
    classroom_id: int,
    request: Request,
    value: str = Form(...),
    comment: str = Form(default=""),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf),
):
    classroom = classroom_or_404(db, classroom_id)
    if not can_access_classroom(current_user, classroom):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to classroom")
    try:
        entry = add_classroom_whitelist_entry(db, classroom=classroom, actor=current_user, value=value, comment=comment)
    except ValueError as exc:
        add_flash(request, "error", str(exc))
    else:
        db.commit()
        request.app.state.firewall_sync()
        if entry.rule_type.value == "URL_PREFIX":
            add_flash(request, "success", "URL-/Pfad-Freigabe gespeichert.")
        else:
            add_flash(request, "success", "Host-Freigabe gespeichert.")
    return RedirectResponse(url=f"/classrooms/{classroom_id}", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/classrooms/{classroom_id}/whitelist/{entry_id}/delete")
async def delete_whitelist(
    classroom_id: int,
    entry_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf),
):
    classroom = classroom_or_404(db, classroom_id)
    if not can_access_classroom(current_user, classroom):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to classroom")
    entry = db.get(ClassroomWhitelistEntry, entry_id)
    if not entry or entry.classroom_id != classroom.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Whitelist entry not found")
    remove_classroom_whitelist_entry(db, entry=entry, actor=current_user)
    db.commit()
    request.app.state.firewall_sync()
    add_flash(request, "success", "Freigaberegel entfernt.")
    return RedirectResponse(url=f"/classrooms/{classroom_id}", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/classrooms/{classroom_id}/templates/attach")
async def attach_template(
    classroom_id: int,
    request: Request,
    template_id: int = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf),
):
    classroom = classroom_or_404(db, classroom_id)
    if not can_access_classroom(current_user, classroom):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to classroom")
    template = db.get(WhitelistTemplate, template_id)
    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    apply_template_to_classroom(db, classroom=classroom, template=template, actor=current_user)
    db.commit()
    request.app.state.firewall_sync()
    add_flash(request, "success", f"Template {template.name} angewendet.")
    return RedirectResponse(url=f"/classrooms/{classroom_id}", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/classrooms/{classroom_id}/templates/{template_id}/detach")
async def detach_template(
    classroom_id: int,
    template_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf),
):
    classroom = classroom_or_404(db, classroom_id)
    if not can_access_classroom(current_user, classroom):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to classroom")
    template = db.get(WhitelistTemplate, template_id)
    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    remove_template_from_classroom(db, classroom=classroom, template=template, actor=current_user)
    db.commit()
    request.app.state.firewall_sync()
    add_flash(request, "success", f"Template {template.name} entfernt.")
    return RedirectResponse(url=f"/classrooms/{classroom_id}", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/classrooms/{classroom_id}/schedules")
async def add_schedule(
    classroom_id: int,
    request: Request,
    weekday: int = Form(...),
    start_time: str = Form(...),
    end_time: str = Form(...),
    action: ScheduleAction = Form(...),
    description: str = Form(default=""),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_schedule_manager),
    _csrf: None = Depends(verify_csrf),
):
    classroom = classroom_or_404(db, classroom_id)
    if not can_access_classroom(current_user, classroom):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to classroom")
    try:
        rule = create_schedule_rule(
            db,
            classroom=classroom,
            actor=current_user,
            weekday=weekday,
            start_time=time.fromisoformat(start_time),
            end_time=time.fromisoformat(end_time),
            action=action,
            description=description,
        )
    except ValueError as exc:
        add_flash(request, "error", str(exc))
    else:
        db.commit()
        add_flash(request, "success", f"Zeitplanregel {rule.id} gespeichert.")
    return RedirectResponse(url=f"/classrooms/{classroom_id}", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/classrooms/{classroom_id}/schedules/{rule_id}/delete")
async def delete_schedule(
    classroom_id: int,
    rule_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_schedule_manager),
    _csrf: None = Depends(verify_csrf),
):
    classroom = classroom_or_404(db, classroom_id)
    if not can_access_classroom(current_user, classroom):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to classroom")
    rule = db.get(ScheduleRule, rule_id)
    if not rule or rule.classroom_id != classroom.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule rule not found")
    remove_schedule_rule(db, rule=rule, actor=current_user)
    db.commit()
    add_flash(request, "success", "Zeitplanregel gelöscht.")
    return RedirectResponse(url=f"/classrooms/{classroom_id}", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/admin/users")
def user_admin(request: Request, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    users = db.scalars(select(User).options(selectinload(User.assigned_classrooms)).order_by(User.full_name)).all()
    classrooms = db.scalars(select(Classroom).order_by(Classroom.name)).all()
    return render_template(
        request,
        "users.html",
        {
            "page_title": "Benutzer",
            "users": users,
            "classrooms": classrooms,
            "roles": [role.value for role in UserRole],
            "current_user": current_user,
        },
    )


@router.post("/admin/users")
async def upsert_user(
    request: Request,
    user_id: int | None = Form(default=None),
    username: str = Form(...),
    full_name: str = Form(...),
    password: str = Form(default=""),
    role: UserRole = Form(...),
    can_manage_schedules: bool = Form(default=False),
    is_active: str = Form(default="true"),
    classroom_ids: list[int] = Form(default=[]),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
    _csrf: None = Depends(verify_csrf),
):
    user = db.get(User, user_id) if user_id else None
    try:
        create_or_update_user(
            db,
            actor=current_user,
            user=user,
            username=username,
            full_name=full_name,
            password=password or None,
            role=role,
            can_manage_schedules=can_manage_schedules,
            classroom_ids=classroom_ids,
            is_active=is_active == "true",
        )
    except ValueError as exc:
        add_flash(request, "error", str(exc))
    else:
        db.commit()
        add_flash(request, "success", "Benutzer gespeichert.")
    return RedirectResponse(url="/admin/users", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/admin/classrooms")
def classroom_admin(request: Request, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    classrooms = db.scalars(select(Classroom).options(selectinload(Classroom.teachers)).order_by(Classroom.name)).all()
    teachers = db.scalars(select(User).where(User.role == UserRole.TEACHER).order_by(User.full_name)).all()
    classroom_stats = {
        "total": len(classrooms),
        "with_vlan": sum(1 for classroom in classrooms if classroom.vlan_id),
        "teachers": len(teachers),
        "assignments": sum(len(classroom.teachers) for classroom in classrooms),
    }
    return render_template(
        request,
        "classrooms.html",
        {
            "page_title": "Schulzimmer",
            "classrooms": classrooms,
            "classroom_stats": classroom_stats,
            "teachers": teachers,
            "current_user": current_user,
        },
    )


@router.post("/admin/classrooms")
async def upsert_classroom(
    request: Request,
    classroom_id: int | None = Form(default=None),
    name: str = Form(...),
    description: str = Form(default=""),
    subnet_cidr: str = Form(...),
    vlan_id: str = Form(default=""),
    teacher_ids: list[int] = Form(default=[]),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
    _csrf: None = Depends(verify_csrf),
):
    classroom = db.get(Classroom, classroom_id) if classroom_id else None
    try:
        create_or_update_classroom(
            db,
            actor=current_user,
            classroom=classroom,
            name=name,
            description=description,
            subnet_cidr=subnet_cidr,
            vlan_id=int(vlan_id) if vlan_id else None,
            teacher_ids=teacher_ids,
        )
    except ValueError as exc:
        add_flash(request, "error", str(exc))
    else:
        db.commit()
        request.app.state.firewall_sync()
        add_flash(request, "success", "Schulzimmer gespeichert.")
    return RedirectResponse(url="/admin/classrooms", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/admin/templates")
def template_admin(request: Request, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    templates = db.scalars(
        select(WhitelistTemplate)
        .options(selectinload(WhitelistTemplate.entries), selectinload(WhitelistTemplate.classrooms))
        .order_by(WhitelistTemplate.name)
    ).all()
    template_stats = {
        "total": len(templates),
        "rules": sum(len(template.entries) for template in templates),
        "hosts": sum(
            1
            for template in templates
            for entry in template.entries
            if entry.rule_type == WhitelistRuleType.HOST
        ),
        "urls": sum(
            1
            for template in templates
            for entry in template.entries
            if entry.rule_type == WhitelistRuleType.URL_PREFIX
        ),
    }
    return render_template(
        request,
        "templates.html",
        {
            "page_title": "Templates",
            "templates": templates,
            "template_stats": template_stats,
            "current_user": current_user,
        },
    )


@router.post("/admin/templates")
async def upsert_template(
    request: Request,
    template_id: int | None = Form(default=None),
    name: str = Form(...),
    description: str = Form(default=""),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
    _csrf: None = Depends(verify_csrf),
):
    template = db.get(WhitelistTemplate, template_id) if template_id else None
    try:
        create_or_update_template(db, actor=current_user, template=template, name=name, description=description)
    except ValueError as exc:
        add_flash(request, "error", str(exc))
    else:
        db.commit()
        add_flash(request, "success", "Template gespeichert.")
    return RedirectResponse(url="/admin/templates", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/admin/templates/{template_id}/entries")
async def add_template_host(
    template_id: int,
    request: Request,
    value: str = Form(...),
    comment: str = Form(default=""),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
    _csrf: None = Depends(verify_csrf),
):
    template = db.get(WhitelistTemplate, template_id)
    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    try:
        add_template_entry(db, template=template, actor=current_user, value=value, comment=comment)
    except ValueError as exc:
        add_flash(request, "error", str(exc))
    else:
        db.commit()
        request.app.state.firewall_sync()
        add_flash(request, "success", "Template-Regel gespeichert.")
    return RedirectResponse(url="/admin/templates", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/admin/templates/{template_id}/entries/{entry_id}/delete")
async def delete_template_host(
    template_id: int,
    entry_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
    _csrf: None = Depends(verify_csrf),
):
    entry = db.get(WhitelistTemplateEntry, entry_id)
    if not entry or entry.template_id != template_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template entry not found")
    remove_template_entry(db, entry=entry, actor=current_user)
    db.commit()
    request.app.state.firewall_sync()
    add_flash(request, "success", "Template-Regel entfernt.")
    return RedirectResponse(url="/admin/templates", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/admin/settings")
def settings_admin(request: Request, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    return render_template(
        request,
        "settings.html",
        {
            "page_title": "Einstellungen",
            "internal_allowed_cidrs": get_setting(db, SETTING_INTERNAL_ALLOWED_CIDRS, request.app.state.settings.internal_allowed_cidrs),
            "schedule_default_state": get_setting(db, SETTING_SCHEDULE_DEFAULT_STATE, request.app.state.settings.schedule_default_state),
            "dns_refresh_interval_minutes": get_setting(
                db,
                SETTING_DNS_REFRESH_INTERVAL_MINUTES,
                str(request.app.state.settings.dns_refresh_interval_minutes),
            ),
            "current_user": current_user,
        },
    )


@router.post("/admin/settings")
async def update_settings(
    request: Request,
    internal_allowed_cidrs: str = Form(...),
    schedule_default_state: InternetState = Form(...),
    dns_refresh_interval_minutes: int = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
    _csrf: None = Depends(verify_csrf),
):
    save_global_settings(
        db,
        actor=current_user,
        internal_allowed_cidrs=internal_allowed_cidrs,
        schedule_default_state=schedule_default_state,
        dns_refresh_interval_minutes=dns_refresh_interval_minutes,
    )
    db.commit()
    request.app.state.firewall_sync()
    reschedule_dns_refresh(getattr(request.app.state, "scheduler", None), dns_refresh_interval_minutes)
    add_flash(request, "success", "Einstellungen gespeichert.")
    return RedirectResponse(url="/admin/settings", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/audit")
def audit_log(request: Request, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    query = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(200)
    if current_user.role != UserRole.ADMIN:
        classroom_ids = [classroom.id for classroom in current_user.assigned_classrooms]
        query = query.where((AuditLog.classroom_id.in_(classroom_ids)) | (AuditLog.actor_user_id == current_user.id))
    entries = db.scalars(query).all()
    audit_stats = {
        "entries": len(entries),
        "actors": len({entry.actor_username for entry in entries}),
        "classrooms": len({entry.classroom_id for entry in entries if entry.classroom_id is not None}),
        "latest_entry": entries[0] if entries else None,
    }
    return render_template(
        request,
        "audit.html",
        {
            "page_title": "Audit-Log",
            "audit_stats": audit_stats,
            "entries": entries,
            "current_user": current_user,
        },
    )
