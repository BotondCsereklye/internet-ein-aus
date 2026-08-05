from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from app.config import Settings
from app.services.config_text import config_comment
from app.services.policy import ClassroomPolicy, WhitelistPolicyRule, policy_snapshot


class WebFilterBackend(ABC):
    mode: str

    @abstractmethod
    def sync(self, policies: list[ClassroomPolicy], internal_cidrs: list[str]) -> None:
        raise NotImplementedError


class DryRunWebFilterBackend(WebFilterBackend):
    mode = "dry-run"

    def __init__(self, app_settings: Settings) -> None:
        self.output_path = Path(app_settings.webfilter_dry_run_output)

    def sync(self, policies: list[ClassroomPolicy], internal_cidrs: list[str]) -> None:
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "mode": self.mode,
            **policy_snapshot(policies, internal_cidrs),
        }
        self.output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


class SquidWebFilterBackend(WebFilterBackend):
    mode = "squid"

    def __init__(self, app_settings: Settings) -> None:
        self.app_settings = app_settings
        self.output_path = Path(app_settings.squid_config_file)

    def sync(self, policies: list[ClassroomPolicy], internal_cidrs: list[str]) -> None:
        self.output_path.write_text(render_squid_config(policies, self.app_settings), encoding="utf-8")


def _url_regex(rule: WhitelistPolicyRule) -> str:
    # Squid only understands its own regex flavor. We generate one regex per
    # stored rule so host rules and URL-prefix rules can share one config format.
    if rule.rule_type == "HOST":
        host = re.escape(rule.normalized_host)
        return rf"^https?://{host}(:[0-9]+)?(/.*)?$"

    parsed = urlparse(rule.normalized_target)
    host = re.escape(parsed.hostname or rule.normalized_host)
    scheme = re.escape(parsed.scheme.lower())
    port_pattern = re.escape(f":{parsed.port}") if parsed.port else r"(:[0-9]+)?"
    path = parsed.path or "/"
    if parsed.params:
        path = f"{path};{parsed.params}"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    return rf"^{scheme}://{host}{port_pattern}{re.escape(path)}.*$"


def render_squid_config(policies: list[ClassroomPolicy], app_settings: Settings) -> str:
    # The generated config mirrors the classroom policies from the database:
    # each classroom gets its own src ACL and its own allow/deny decision path.
    lines = [
        "# Managed by Classroom Internet Control",
        "cache deny all",
        "via off",
        "forwarded_for delete",
        f"visible_hostname {app_settings.squid_visible_hostname}",
        f"http_port {app_settings.squid_http_port} intercept",
        (
            "https_port "
            f"{app_settings.squid_https_port} intercept ssl-bump "
            f"cert={app_settings.squid_tls_cert_path} "
            f"key={app_settings.squid_tls_key_path} "
            "generate-host-certificates=on "
            f"dynamic_cert_mem_cache_size={app_settings.squid_dynamic_cert_mem_cache_mb}MB"
        ),
        (
            "sslcrtd_program /usr/lib/squid/security_file_certgen "
            f"-s {app_settings.squid_tls_db_path} "
            f"-M {app_settings.squid_dynamic_cert_mem_cache_mb}MB"
        ),
        "acl step1 at_step SslBump1",
        "ssl_bump peek step1",
        "ssl_bump bump all",
        "http_access allow localhost manager",
        "http_access deny manager",
        "",
    ]

    for policy in policies:
        classroom_acl = f"classroom_{policy.classroom_id}"
        lines.append(f"# {config_comment(policy.classroom_name)} ({policy.subnet_cidr})")
        lines.append(f"acl {classroom_acl} src {policy.subnet_cidr}")
        if policy.internet_state == "INTERNET_ON":
            lines.append(f"http_access allow {classroom_acl}")
            lines.append("")
            continue
        for index, rule in enumerate(policy.whitelist_rules, start=1):
            rule_acl = f"{classroom_acl}_rule_{index}"
            lines.append(f"# allow {rule.normalized_target}")
            lines.append(f"acl {rule_acl} url_regex -i {_url_regex(rule)}")
            lines.append(f"http_access allow {classroom_acl} {rule_acl}")
        lines.append(f"http_access deny {classroom_acl}")
        lines.append("")

    lines.append("http_access deny all")
    return "\n".join(lines) + "\n"


def build_webfilter_backend(app_settings: Settings) -> WebFilterBackend:
    if app_settings.webfilter_backend == "squid":
        return SquidWebFilterBackend(app_settings)
    return DryRunWebFilterBackend(app_settings)
