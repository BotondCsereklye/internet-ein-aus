from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import hash_password, validate_password_strength, verify_password
from app.config import Settings
from app.enums import InternetState, ScheduleAction, UserRole
from app.models import (
    Classroom,
    ClassroomWhitelistEntry,
    ScheduleRule,
    User,
    WhitelistTemplate,
    WhitelistTemplateEntry,
)
from app.services.audit import log_action
from app.services.config_text import normalize_config_label
from app.services.policy import normalize_whitelist_target, validate_subnet_cidr
from app.services.schedule_logic import normalize_schedule_description, next_schedule_boundary, validate_schedule_window
from app.services.settings import (
    SETTING_DNS_REFRESH_INTERVAL_MINUTES,
    SETTING_INTERNAL_ALLOWED_CIDRS,
    SETTING_SCHEDULE_DEFAULT_STATE,
    set_setting,
)


def now_in_timezone(app_settings: Settings) -> datetime:
    return datetime.now(ZoneInfo(app_settings.timezone)).replace(tzinfo=None)


def can_access_classroom(user: User, classroom: Classroom) -> bool:
    if user.role == UserRole.ADMIN:
        return True
    return any(assigned.id == classroom.id for assigned in user.assigned_classrooms)


def assign_classrooms_to_user(session: Session, user: User, classroom_ids: list[int]) -> None:
    if user.role == UserRole.ADMIN:
        user.assigned_classrooms = session.scalars(select(Classroom).order_by(Classroom.name)).all()
        return
    if not classroom_ids:
        user.assigned_classrooms = []
        return
    classrooms = session.scalars(select(Classroom).where(Classroom.id.in_(classroom_ids)).order_by(Classroom.name)).all()
    user.assigned_classrooms = classrooms


def assign_teachers_to_classroom(session: Session, classroom: Classroom, teacher_ids: list[int]) -> None:
    if not teacher_ids:
        classroom.teachers = []
        return
    teachers = session.scalars(
        select(User)
        .where(User.id.in_(teacher_ids), User.role == UserRole.TEACHER, User.is_active.is_(True))
        .order_by(User.full_name)
    ).all()
    classroom.teachers = teachers


def create_or_update_user(
    session: Session,
    *,
    actor: User | None,
    username: str,
    full_name: str,
    role: UserRole,
    can_manage_schedules: bool,
    classroom_ids: list[int],
    password: str | None = None,
    user: User | None = None,
    is_active: bool = True,
) -> User:
    normalized_username = username.strip().lower()
    existing = session.scalar(select(User).where(User.username == normalized_username))
    if existing and (user is None or existing.id != user.id):
        raise ValueError("Username already exists")
    if user is None:
        if not password:
            raise ValueError("Password is required for new users")
        validate_password_strength(password)
        user = User(
            username=normalized_username,
            full_name=full_name.strip(),
            role=role,
            can_manage_schedules=can_manage_schedules,
            password_hash=hash_password(password),
            is_active=is_active,
        )
        session.add(user)
        session.flush()
        action = "user.created"
    else:
        user.username = normalized_username
        user.full_name = full_name.strip()
        user.role = role
        user.can_manage_schedules = can_manage_schedules
        user.is_active = is_active
        if password:
            validate_password_strength(password)
            user.password_hash = hash_password(password)
        action = "user.updated"
    assign_classrooms_to_user(session, user, classroom_ids)
    session.flush()
    log_action(
        session,
        actor,
        action,
        "user",
        entity_id=user.id,
        details={
            "username": user.username,
            "role": user.role.value,
            "classroom_ids": [classroom.id for classroom in user.assigned_classrooms],
        },
    )
    return user


def change_user_password(
    session: Session,
    *,
    actor: User,
    user: User,
    current_password: str,
    new_password: str,
    confirm_password: str,
) -> User:
    if not verify_password(current_password, user.password_hash):
        raise ValueError("Das aktuelle Passwort ist nicht korrekt.")
    if new_password != confirm_password:
        raise ValueError("Die neuen Passwörter stimmen nicht überein.")
    if current_password == new_password:
        raise ValueError("Das neue Passwort muss sich vom aktuellen Passwort unterscheiden.")
    validate_password_strength(new_password)
    user.password_hash = hash_password(new_password)
    session.flush()
    log_action(
        session,
        actor,
        "user.password_changed",
        "user",
        entity_id=user.id,
        details={"changed_by_self": actor.id == user.id},
    )
    return user


def create_or_update_classroom(
    session: Session,
    *,
    actor: User | None,
    name: str,
    description: str,
    subnet_cidr: str,
    vlan_id: int | None,
    teacher_ids: list[int],
    classroom: Classroom | None = None,
) -> Classroom:
    normalized_name = normalize_config_label(name, field_name="Classroom name")
    normalized_subnet = validate_subnet_cidr(subnet_cidr)
    existing = session.scalar(select(Classroom).where(Classroom.name == normalized_name))
    if existing and (classroom is None or existing.id != classroom.id):
        raise ValueError("Classroom name already exists")
    existing_subnet = session.scalar(select(Classroom).where(Classroom.subnet_cidr == normalized_subnet))
    if existing_subnet and (classroom is None or existing_subnet.id != classroom.id):
        raise ValueError("Subnet already belongs to another classroom")

    if classroom is None:
        classroom = Classroom(
            name=normalized_name,
            description=description.strip(),
            subnet_cidr=normalized_subnet,
            vlan_id=vlan_id,
        )
        session.add(classroom)
        session.flush()
        action = "classroom.created"
    else:
        classroom.name = normalized_name
        classroom.description = description.strip()
        classroom.subnet_cidr = normalized_subnet
        classroom.vlan_id = vlan_id
        action = "classroom.updated"

    assign_teachers_to_classroom(session, classroom, teacher_ids)
    session.flush()
    log_action(
        session,
        actor,
        action,
        "classroom",
        entity_id=classroom.id,
        classroom_id=classroom.id,
        details={
            "name": classroom.name,
            "subnet_cidr": classroom.subnet_cidr,
            "vlan_id": classroom.vlan_id,
            "teacher_ids": [teacher.id for teacher in classroom.teachers],
        },
    )
    return classroom


def set_classroom_state(
    session: Session,
    classroom: Classroom,
    state: InternetState,
    *,
    actor: User | None,
    app_settings: Settings,
    source: str,
) -> Classroom:
    current_time = now_in_timezone(app_settings)
    previous_state = classroom.internet_state.value
    classroom.internet_state = state
    classroom.state_source = source
    classroom.state_updated_at = current_time

    if source == "manual":
        classroom.manual_override_until = next_schedule_boundary(classroom.schedule_rules, current_time, app_settings.timezone)
        classroom.manual_override_by_user_id = actor.id if actor else None
    else:
        classroom.manual_override_until = None
        classroom.manual_override_by_user_id = None

    session.flush()
    log_action(
        session,
        actor,
        "classroom.state_changed",
        "classroom",
        entity_id=classroom.id,
        classroom_id=classroom.id,
        details={
            "previous_state": previous_state,
            "new_state": state.value,
            "source": source,
            "manual_override_until": classroom.manual_override_until.isoformat() if classroom.manual_override_until else None,
        },
    )
    return classroom


def add_classroom_whitelist_entry(
    session: Session,
    *,
    classroom: Classroom,
    actor: User | None,
    value: str,
    comment: str,
) -> ClassroomWhitelistEntry:
    target = normalize_whitelist_target(value)
    existing = session.scalar(
        select(ClassroomWhitelistEntry).where(
            ClassroomWhitelistEntry.classroom_id == classroom.id,
            ClassroomWhitelistEntry.normalized_target == target.normalized_target,
        )
    )
    if existing:
        raise ValueError("Whitelist entry already exists")
    entry = ClassroomWhitelistEntry(
        classroom=classroom,
        raw_value=target.raw_value,
        rule_type=target.rule_type,
        normalized_target=target.normalized_target,
        normalized_host=target.normalized_host,
        comment=comment.strip(),
        created_by=actor,
    )
    session.add(entry)
    session.flush()
    log_action(
        session,
        actor,
        "classroom.whitelist_entry_added",
        "classroom_whitelist_entry",
        entity_id=entry.id,
        classroom_id=classroom.id,
        details={
            "raw_value": entry.raw_value,
            "rule_type": entry.rule_type.value,
            "normalized_target": entry.normalized_target,
            "normalized_host": entry.normalized_host,
        },
    )
    return entry


def remove_classroom_whitelist_entry(
    session: Session,
    *,
    entry: ClassroomWhitelistEntry,
    actor: User | None,
) -> None:
    classroom_id = entry.classroom_id
    details = {
        "rule_type": entry.rule_type.value,
        "normalized_target": entry.normalized_target,
        "normalized_host": entry.normalized_host,
    }
    session.delete(entry)
    session.flush()
    log_action(
        session,
        actor,
        "classroom.whitelist_entry_removed",
        "classroom_whitelist_entry",
        entity_id=None,
        classroom_id=classroom_id,
        details=details,
    )


def create_or_update_template(
    session: Session,
    *,
    actor: User | None,
    name: str,
    description: str,
    template: WhitelistTemplate | None = None,
) -> WhitelistTemplate:
    existing = session.scalar(select(WhitelistTemplate).where(WhitelistTemplate.name == name.strip()))
    if existing and (template is None or existing.id != template.id):
        raise ValueError("Template name already exists")
    if template is None:
        template = WhitelistTemplate(name=name.strip(), description=description.strip())
        session.add(template)
        session.flush()
        action = "template.created"
    else:
        template.name = name.strip()
        template.description = description.strip()
        action = "template.updated"
    session.flush()
    log_action(
        session,
        actor,
        action,
        "whitelist_template",
        entity_id=template.id,
        details={"name": template.name},
    )
    return template


def add_template_entry(
    session: Session,
    *,
    template: WhitelistTemplate,
    actor: User | None,
    value: str,
    comment: str,
) -> WhitelistTemplateEntry:
    target = normalize_whitelist_target(value)
    existing = session.scalar(
        select(WhitelistTemplateEntry).where(
            WhitelistTemplateEntry.template_id == template.id,
            WhitelistTemplateEntry.normalized_target == target.normalized_target,
        )
    )
    if existing:
        raise ValueError("Template entry already exists")
    entry = WhitelistTemplateEntry(
        template=template,
        raw_value=target.raw_value,
        rule_type=target.rule_type,
        normalized_target=target.normalized_target,
        normalized_host=target.normalized_host,
        comment=comment.strip(),
    )
    session.add(entry)
    session.flush()
    log_action(
        session,
        actor,
        "template.entry_added",
        "whitelist_template_entry",
        entity_id=entry.id,
        details={
            "template_id": template.id,
            "rule_type": entry.rule_type.value,
            "normalized_target": entry.normalized_target,
            "normalized_host": entry.normalized_host,
        },
    )
    return entry


def remove_template_entry(session: Session, *, entry: WhitelistTemplateEntry, actor: User | None) -> None:
    template_id = entry.template_id
    rule_type = entry.rule_type.value
    normalized_target = entry.normalized_target
    normalized_host = entry.normalized_host
    session.delete(entry)
    session.flush()
    log_action(
        session,
        actor,
        "template.entry_removed",
        "whitelist_template_entry",
        details={
            "template_id": template_id,
            "rule_type": rule_type,
            "normalized_target": normalized_target,
            "normalized_host": normalized_host,
        },
    )


def apply_template_to_classroom(
    session: Session,
    *,
    classroom: Classroom,
    template: WhitelistTemplate,
    actor: User | None,
) -> None:
    if template not in classroom.templates:
        classroom.templates.append(template)
        session.flush()
        log_action(
            session,
            actor,
            "classroom.template_applied",
            "classroom_template_assignment",
            classroom_id=classroom.id,
            details={"template_id": template.id, "template_name": template.name},
        )


def remove_template_from_classroom(
    session: Session,
    *,
    classroom: Classroom,
    template: WhitelistTemplate,
    actor: User | None,
) -> None:
    if template in classroom.templates:
        classroom.templates.remove(template)
        session.flush()
        log_action(
            session,
            actor,
            "classroom.template_removed",
            "classroom_template_assignment",
            classroom_id=classroom.id,
            details={"template_id": template.id, "template_name": template.name},
        )


def create_schedule_rule(
    session: Session,
    *,
    classroom: Classroom,
    actor: User | None,
    weekday: int,
    start_time,
    end_time,
    action: ScheduleAction,
    description: str,
) -> ScheduleRule:
    validate_schedule_window(classroom.schedule_rules, weekday, start_time, end_time)
    rule = ScheduleRule(
        classroom=classroom,
        created_by=actor,
        weekday=weekday,
        start_time=start_time,
        end_time=end_time,
        action=action,
        description=normalize_schedule_description(description),
    )
    session.add(rule)
    session.flush()
    log_action(
        session,
        actor,
        "schedule.created",
        "schedule_rule",
        entity_id=rule.id,
        classroom_id=classroom.id,
        details={
            "weekday": weekday,
            "start_time": rule.start_time.isoformat(timespec="minutes"),
            "end_time": rule.end_time.isoformat(timespec="minutes"),
            "action": rule.action.value,
        },
    )
    return rule


def remove_schedule_rule(session: Session, *, rule: ScheduleRule, actor: User | None) -> None:
    classroom_id = rule.classroom_id
    details = {
        "weekday": rule.weekday,
        "start_time": rule.start_time.isoformat(timespec="minutes"),
        "end_time": rule.end_time.isoformat(timespec="minutes"),
        "action": rule.action.value,
    }
    session.delete(rule)
    session.flush()
    log_action(
        session,
        actor,
        "schedule.deleted",
        "schedule_rule",
        classroom_id=classroom_id,
        details=details,
    )


def save_global_settings(
    session: Session,
    *,
    actor: User | None,
    internal_allowed_cidrs: str,
    schedule_default_state: InternetState,
    dns_refresh_interval_minutes: int,
) -> None:
    from app.services.settings import normalize_internal_allowed_cidrs

    normalized_internal_cidrs = ", ".join(normalize_internal_allowed_cidrs(internal_allowed_cidrs))
    set_setting(session, SETTING_INTERNAL_ALLOWED_CIDRS, normalized_internal_cidrs, actor)
    set_setting(session, SETTING_SCHEDULE_DEFAULT_STATE, schedule_default_state.value, actor)
    set_setting(session, SETTING_DNS_REFRESH_INTERVAL_MINUTES, str(dns_refresh_interval_minutes), actor)
    log_action(
        session,
        actor,
        "settings.updated",
        "global_settings",
        details={
            "internal_allowed_cidrs": normalized_internal_cidrs,
            "schedule_default_state": schedule_default_state.value,
            "dns_refresh_interval_minutes": dns_refresh_interval_minutes,
        },
    )
