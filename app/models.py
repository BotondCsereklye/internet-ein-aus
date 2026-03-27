from __future__ import annotations

from datetime import datetime, time

from sqlalchemy import Boolean, Column, DateTime, Enum, ForeignKey, Integer, String, Table, Text, Time, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.enums import InternetState, ScheduleAction, UserRole, WhitelistRuleType


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


classroom_teacher_assignments = Table(
    "classroom_teacher_assignments",
    Base.metadata,
    Column("classroom_id", ForeignKey("classrooms.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
)


classroom_template_assignments = Table(
    "classroom_template_assignments",
    Base.metadata,
    Column("classroom_id", ForeignKey("classrooms.id", ondelete="CASCADE"), primary_key=True),
    Column("template_id", ForeignKey("whitelist_templates.id", ondelete="CASCADE"), primary_key=True),
)


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), nullable=False, default=UserRole.TEACHER)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    can_manage_schedules: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    assigned_classrooms: Mapped[list["Classroom"]] = relationship(
        secondary=classroom_teacher_assignments,
        back_populates="teachers",
    )


class Classroom(TimestampMixin, Base):
    __tablename__ = "classrooms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    subnet_cidr: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    vlan_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    internet_state: Mapped[InternetState] = mapped_column(
        Enum(InternetState),
        default=InternetState.INTERNET_ON,
        nullable=False,
    )
    state_source: Mapped[str] = mapped_column(String(32), default="bootstrap", nullable=False)
    state_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    manual_override_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    manual_override_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    teachers: Mapped[list[User]] = relationship(
        secondary=classroom_teacher_assignments,
        back_populates="assigned_classrooms",
    )
    whitelist_entries: Mapped[list["ClassroomWhitelistEntry"]] = relationship(
        back_populates="classroom",
        cascade="all, delete-orphan",
        order_by="ClassroomWhitelistEntry.normalized_target",
    )
    templates: Mapped[list["WhitelistTemplate"]] = relationship(
        secondary=classroom_template_assignments,
        back_populates="classrooms",
        order_by="WhitelistTemplate.name",
    )
    schedule_rules: Mapped[list["ScheduleRule"]] = relationship(
        back_populates="classroom",
        cascade="all, delete-orphan",
        order_by="(ScheduleRule.weekday, ScheduleRule.start_time)",
    )


class ClassroomWhitelistEntry(TimestampMixin, Base):
    __tablename__ = "classroom_whitelist_entries"
    __table_args__ = (UniqueConstraint("classroom_id", "normalized_target", name="uq_classroom_target"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    classroom_id: Mapped[int] = mapped_column(ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    raw_value: Mapped[str] = mapped_column(String(1024), nullable=False)
    rule_type: Mapped[WhitelistRuleType] = mapped_column(Enum(WhitelistRuleType), nullable=False, default=WhitelistRuleType.HOST)
    normalized_target: Mapped[str] = mapped_column(String(1024), nullable=False)
    normalized_host: Mapped[str] = mapped_column(String(255), nullable=False)
    comment: Mapped[str] = mapped_column(String(255), default="", nullable=False)

    classroom: Mapped[Classroom] = relationship(back_populates="whitelist_entries")
    created_by: Mapped[User | None] = relationship()


class WhitelistTemplate(TimestampMixin, Base):
    __tablename__ = "whitelist_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)

    entries: Mapped[list["WhitelistTemplateEntry"]] = relationship(
        back_populates="template",
        cascade="all, delete-orphan",
        order_by="WhitelistTemplateEntry.normalized_target",
    )
    classrooms: Mapped[list[Classroom]] = relationship(
        secondary=classroom_template_assignments,
        back_populates="templates",
    )


class WhitelistTemplateEntry(TimestampMixin, Base):
    __tablename__ = "whitelist_template_entries"
    __table_args__ = (UniqueConstraint("template_id", "normalized_target", name="uq_template_target"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    template_id: Mapped[int] = mapped_column(ForeignKey("whitelist_templates.id", ondelete="CASCADE"), nullable=False)
    raw_value: Mapped[str] = mapped_column(String(1024), nullable=False)
    rule_type: Mapped[WhitelistRuleType] = mapped_column(Enum(WhitelistRuleType), nullable=False, default=WhitelistRuleType.HOST)
    normalized_target: Mapped[str] = mapped_column(String(1024), nullable=False)
    normalized_host: Mapped[str] = mapped_column(String(255), nullable=False)
    comment: Mapped[str] = mapped_column(String(255), default="", nullable=False)

    template: Mapped[WhitelistTemplate] = relationship(back_populates="entries")


class ScheduleRule(TimestampMixin, Base):
    __tablename__ = "schedule_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    classroom_id: Mapped[int] = mapped_column(ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    action: Mapped[ScheduleAction] = mapped_column(Enum(ScheduleAction), nullable=False)
    description: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    classroom: Mapped[Classroom] = relationship(back_populates="schedule_rules")
    created_by: Mapped[User | None] = relationship()


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    actor_username: Mapped[str] = mapped_column(String(64), default="system", nullable=False)
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    classroom_id: Mapped[int | None] = mapped_column(ForeignKey("classrooms.id"), nullable=True)
    details_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)

    actor: Mapped[User | None] = relationship()
    classroom: Mapped[Classroom | None] = relationship()


class GlobalSetting(Base):
    __tablename__ = "global_settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    updated_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    updated_by: Mapped[User | None] = relationship()
