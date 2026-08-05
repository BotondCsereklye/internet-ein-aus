from __future__ import annotations

import ipaddress

from sqlalchemy.orm import Session

from app.config import Settings
from app.enums import InternetState
from app.models import GlobalSetting, User


SETTING_INTERNAL_ALLOWED_CIDRS = "internal_allowed_cidrs"
SETTING_SCHEDULE_DEFAULT_STATE = "schedule_default_state"
SETTING_DNS_REFRESH_INTERVAL_MINUTES = "dns_refresh_interval_minutes"


def ensure_default_settings(session: Session, app_settings: Settings) -> None:
    defaults = {
        SETTING_INTERNAL_ALLOWED_CIDRS: app_settings.internal_allowed_cidrs,
        SETTING_SCHEDULE_DEFAULT_STATE: app_settings.schedule_default_state,
        SETTING_DNS_REFRESH_INTERVAL_MINUTES: str(app_settings.dns_refresh_interval_minutes),
    }
    for key, value in defaults.items():
        if session.get(GlobalSetting, key) is None:
            session.add(GlobalSetting(key=key, value=value))
    session.flush()


def get_setting(session: Session, key: str, default: str) -> str:
    setting = session.get(GlobalSetting, key)
    return setting.value if setting else default


def set_setting(session: Session, key: str, value: str, actor: User | None = None) -> None:
    setting = session.get(GlobalSetting, key)
    if setting is None:
        setting = GlobalSetting(key=key, value=value, updated_by=actor)
        session.add(setting)
    else:
        setting.value = value
        setting.updated_by = actor
    session.flush()


def get_internal_allowed_cidrs(session: Session, app_settings: Settings) -> list[str]:
    raw = get_setting(session, SETTING_INTERNAL_ALLOWED_CIDRS, app_settings.internal_allowed_cidrs)
    return normalize_internal_allowed_cidrs(raw)


def normalize_internal_allowed_cidrs(raw_value: str) -> list[str]:
    cidrs: list[str] = []
    for raw_entry in raw_value.split(","):
        entry = raw_entry.strip()
        if not entry:
            continue
        try:
            network = ipaddress.ip_network(entry, strict=False)
        except ValueError as exc:
            raise ValueError("Invalid internal CIDR") from exc
        if network.version != 4:
            raise ValueError("Only IPv4 internal CIDRs are supported")
        cidrs.append(str(network))
    if not cidrs:
        raise ValueError("At least one internal CIDR is required")
    return cidrs


def get_schedule_default_state(session: Session, app_settings: Settings) -> InternetState:
    raw = get_setting(session, SETTING_SCHEDULE_DEFAULT_STATE, app_settings.schedule_default_state)
    return InternetState(raw)


def get_dns_refresh_interval_minutes(session: Session, app_settings: Settings) -> int:
    raw = get_setting(
        session,
        SETTING_DNS_REFRESH_INTERVAL_MINUTES,
        str(app_settings.dns_refresh_interval_minutes),
    )
    return int(raw)
