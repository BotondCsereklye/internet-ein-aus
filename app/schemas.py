from __future__ import annotations

from datetime import datetime, time

from pydantic import BaseModel, Field, field_validator

from app.enums import InternetState, ScheduleAction, UserRole


class LoginRequest(BaseModel):
    username: str
    password: str


class ToggleRequest(BaseModel):
    state: InternetState


class WhitelistEntryRequest(BaseModel):
    value: str = Field(min_length=1, max_length=1024)
    comment: str = Field(default="", max_length=255)


class TemplateAssignmentRequest(BaseModel):
    template_id: int


class ScheduleRuleRequest(BaseModel):
    weekday: int = Field(ge=0, le=6)
    start_time: time
    end_time: time
    action: ScheduleAction
    description: str = Field(default="", max_length=255)

    @field_validator("end_time")
    @classmethod
    def validate_time_order(cls, value: time, info) -> time:
        start_time = info.data.get("start_time")
        if start_time and value <= start_time:
            raise ValueError("end_time must be after start_time")
        return value


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=10, max_length=128)
    role: UserRole
    can_manage_schedules: bool = True
    classroom_ids: list[int] = Field(default_factory=list)


class ClassroomCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=2000)
    subnet_cidr: str = Field(min_length=9, max_length=64)
    vlan_id: int | None = Field(default=None, ge=1, le=4094)
    teacher_ids: list[int] = Field(default_factory=list)


class TemplateCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=2000)


class TemplateEntryRequest(BaseModel):
    value: str = Field(min_length=1, max_length=1024)
    comment: str = Field(default="", max_length=255)


class SettingsUpdateRequest(BaseModel):
    internal_allowed_cidrs: str = Field(min_length=1, max_length=2000)
    schedule_default_state: InternetState
    dns_refresh_interval_minutes: int = Field(ge=1, le=1440)


class UserSummary(BaseModel):
    id: int
    username: str
    full_name: str
    role: UserRole


class ClassroomSummary(BaseModel):
    id: int
    name: str
    description: str
    subnet_cidr: str
    vlan_id: int | None
    internet_state: InternetState
    state_source: str
    state_updated_at: datetime
    manual_override_until: datetime | None


class AuditEntryResponse(BaseModel):
    id: int
    created_at: datetime
    actor_username: str
    action: str
    entity_type: str
    entity_id: int | None
    classroom_id: int | None
    details_json: str
