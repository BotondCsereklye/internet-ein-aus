from __future__ import annotations

from datetime import datetime
from enum import Enum


INTERNET_STATE_LABELS = {
    "INTERNET_ON": "Internet freigegeben",
    "INTERNET_OFF": "Internet gesperrt",
}

STATE_SOURCE_LABELS = {
    "bootstrap": "Initialisierung",
    "manual": "Manuelle Schaltung",
    "schedule": "Zeitplan",
    "system": "System",
}

ROLE_LABELS = {
    "ADMIN": "Administrator",
    "TEACHER": "Lehrperson",
}

AUDIT_ACTION_LABELS = {
    "classroom.created": "Schulzimmer angelegt",
    "classroom.updated": "Schulzimmer aktualisiert",
    "classroom.state_changed": "Internetstatus geändert",
    "classroom.template_applied": "Template zugewiesen",
    "classroom.template_removed": "Template entfernt",
    "classroom.whitelist_entry_added": "Freigaberegel hinzugefügt",
    "classroom.whitelist_entry_removed": "Freigaberegel entfernt",
    "schedule.created": "Zeitplanregel angelegt",
    "schedule.deleted": "Zeitplanregel gelöscht",
    "settings.updated": "Einstellungen aktualisiert",
    "template.created": "Template angelegt",
    "template.entry_added": "Template-Regel hinzugefügt",
    "template.entry_removed": "Template-Regel entfernt",
    "template.updated": "Template aktualisiert",
    "user.created": "Benutzer angelegt",
    "user.password_changed": "Passwort geändert",
    "user.updated": "Benutzer aktualisiert",
}

ENTITY_TYPE_LABELS = {
    "classroom": "Schulzimmer",
    "classroom_template_assignment": "Template-Zuweisung",
    "classroom_whitelist_entry": "Freigaberegel",
    "global_settings": "Einstellungen",
    "schedule_rule": "Zeitplanregel",
    "user": "Benutzer",
    "whitelist_template": "Whitelist-Template",
    "whitelist_template_entry": "Template-Regel",
}

WHITELIST_RULE_TYPE_LABELS = {
    "HOST": "Gesamter Host",
    "URL_PREFIX": "URL/Pfad-Präfix",
}


def _value(raw_value) -> str:
    if isinstance(raw_value, Enum):
        return raw_value.value
    return str(raw_value)


def internet_state_label(raw_value) -> str:
    value = _value(raw_value)
    return INTERNET_STATE_LABELS.get(value, value)


def state_source_label(raw_value) -> str:
    value = _value(raw_value)
    return STATE_SOURCE_LABELS.get(value, value)


def role_label(raw_value) -> str:
    value = _value(raw_value)
    return ROLE_LABELS.get(value, value)


def audit_action_label(raw_value) -> str:
    value = _value(raw_value)
    return AUDIT_ACTION_LABELS.get(value, value)


def entity_type_label(raw_value) -> str:
    value = _value(raw_value)
    return ENTITY_TYPE_LABELS.get(value, value)


def datetime_label(value) -> str:
    if isinstance(value, datetime):
        return value.strftime("%d.%m.%Y %H:%M")
    if value is None:
        return "-"
    return str(value)


def whitelist_rule_type_label(raw_value) -> str:
    value = _value(raw_value)
    return WHITELIST_RULE_TYPE_LABELS.get(value, value)
