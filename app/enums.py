from __future__ import annotations

from enum import Enum


class UserRole(str, Enum):
    ADMIN = "ADMIN"
    TEACHER = "TEACHER"


class InternetState(str, Enum):
    INTERNET_ON = "INTERNET_ON"
    INTERNET_OFF = "INTERNET_OFF"


class ScheduleAction(str, Enum):
    INTERNET_ON = "INTERNET_ON"
    INTERNET_OFF = "INTERNET_OFF"


class WhitelistRuleType(str, Enum):
    HOST = "HOST"
    URL_PREFIX = "URL_PREFIX"
