from __future__ import annotations

import ipaddress
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PLACEHOLDER_SECRET_KEY = "replace-with-a-long-random-local-secret"
PLACEHOLDER_ADMIN_PASSWORD = "replace-this-admin-password-123"
INSECURE_SECRET_KEYS = {PLACEHOLDER_SECRET_KEY, "CHANGE_ME_LONG_RANDOM_SECRET"}
INSECURE_ADMIN_PASSWORDS = {PLACEHOLDER_ADMIN_PASSWORD, "CHANGE_ME_LONG_RANDOM_ADMIN_PASSWORD"}


class Settings(BaseSettings):
    app_name: str = "Classroom Internet Control"
    environment: str = "development"
    debug: bool = False
    secret_key: str = Field(default="replace-with-a-long-random-local-secret", min_length=16)
    database_url: str = "sqlite:///./data/classroomctl.db"
    session_cookie_name: str = "classroomctl_session"
    session_https_only: bool = False
    bootstrap_admin_username: str = "admin"
    bootstrap_admin_password: str = "replace-this-admin-password-123"
    bootstrap_admin_full_name: str = "Default Administrator"
    firewall_backend: str = "dry-run"
    firewall_apply_enabled: bool = False
    nft_binary: str = "nft"
    firewall_state_file: str = "./var/classroomctl.nft"
    firewall_dry_run_output: str = "./var/firewall-state.json"
    webfilter_backend: str = "dry-run"
    webfilter_dry_run_output: str = "./var/webfilter-state.json"
    squid_config_file: str = "./var/classroomctl-squid.conf"
    squid_http_port: int = 3129
    squid_https_port: int = 3130
    squid_visible_hostname: str = "classroomctl-proxy.local"
    squid_tls_cert_path: str = "/etc/squid/classroomctl-proxy.pem"
    squid_tls_key_path: str = "/etc/squid/classroomctl-proxy.key"
    squid_tls_db_path: str = "/var/lib/ssl_db"
    squid_dynamic_cert_mem_cache_mb: int = 16
    scheduler_enabled: bool = True
    scheduler_interval_seconds: int = 60
    dns_refresh_interval_minutes: int = 5
    timezone: str = "Europe/Zurich"
    internal_allowed_cidrs: str = "10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"
    schedule_default_state: str = "INTERNET_ON"
    host: str = "127.0.0.1"
    port: int = 8000

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @field_validator("debug", mode="before")
    @classmethod
    def normalize_debug_value(cls, value):
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"1", "true", "yes", "on", "debug"}:
                return True
            if normalized in {"0", "false", "no", "off", "release", "prod", "production"}:
                return False
        return value

    @model_validator(mode="after")
    def reject_insecure_runtime_settings(self):
        errors: list[str] = []
        is_production = self.environment.strip().lower() in {"production", "prod"}
        is_network_exposed = _is_network_exposed_host(self.host)

        if is_production or is_network_exposed:
            scope = "production" if is_production else "network-exposed runs"
            if self.secret_key in INSECURE_SECRET_KEYS:
                errors.append(f"SECRET_KEY must be changed for {scope}.")
            if self.bootstrap_admin_password in INSECURE_ADMIN_PASSWORDS:
                errors.append(f"BOOTSTRAP_ADMIN_PASSWORD must be changed for {scope}.")

        if is_production:
            if not self.session_https_only:
                errors.append("SESSION_HTTPS_ONLY must be true in production.")
            if self.debug:
                errors.append("DEBUG must be false in production.")

        if errors:
            raise ValueError(" ".join(errors))

        return self

    @property
    def base_dir(self) -> Path:
        return Path(__file__).resolve().parent.parent

    @property
    def template_dir(self) -> Path:
        return self.base_dir / "app" / "templates"

    @property
    def static_dir(self) -> Path:
        return self.base_dir / "app" / "static"

    @property
    def parsed_internal_allowed_cidrs(self) -> list[str]:
        return [entry.strip() for entry in self.internal_allowed_cidrs.split(",") if entry.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def _is_network_exposed_host(host: str) -> bool:
    normalized = host.strip().lower()
    if normalized in {"", "localhost"}:
        return False
    try:
        address = ipaddress.ip_address(normalized)
    except ValueError:
        return True
    return not address.is_loopback
