from __future__ import annotations

import json
import logging
import subprocess
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path

from app.config import Settings
from app.services.config_text import config_comment
from app.services.policy import ClassroomPolicy, policy_snapshot
from app.services.settings import normalize_internal_allowed_cidrs


logger = logging.getLogger(__name__)


class FirewallBackend(ABC):
    mode: str

    @abstractmethod
    def sync(self, policies: list[ClassroomPolicy], internal_cidrs: list[str]) -> None:
        raise NotImplementedError


class DryRunFirewallBackend(FirewallBackend):
    mode = "dry-run"

    def __init__(self, app_settings: Settings) -> None:
        self.output_path = Path(app_settings.firewall_dry_run_output)

    def sync(self, policies: list[ClassroomPolicy], internal_cidrs: list[str]) -> None:
        # Dry-run keeps the desired Linux state visible in JSON without touching
        # the host firewall. This is useful for demos, tests and code review.
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "mode": self.mode,
            **policy_snapshot(policies, internal_cidrs),
        }
        self.output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        logger.info("Dry-run firewall state written to %s", self.output_path)


class NftablesFirewallBackend(FirewallBackend):
    mode = "nftables"

    def __init__(self, app_settings: Settings) -> None:
        self.app_settings = app_settings
        self.nft_binary = app_settings.nft_binary
        self.state_file = Path(app_settings.firewall_state_file)
        self.apply_enabled = app_settings.firewall_apply_enabled

    def sync(self, policies: list[ClassroomPolicy], internal_cidrs: list[str]) -> None:
        # We always render the full managed ruleset first so the same file can be
        # inspected in dry-runs and applied unchanged in production.
        content = render_nftables_ruleset(policies, internal_cidrs, self.app_settings)
        self.state_file.write_text(content, encoding="utf-8")
        logger.info("Managed nftables ruleset written to %s", self.state_file)
        if not self.apply_enabled:
            logger.info("firewall_apply_enabled=false, skipping nft command execution")
            return
        self._delete_existing_table()
        result = subprocess.run(
            [self.nft_binary, "-f", str(self.state_file)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            logger.error("nft apply failed: %s", result.stderr.strip())
            raise RuntimeError(f"nft apply failed: {result.stderr.strip()}")
        logger.info("Managed nftables ruleset successfully applied")

    def _delete_existing_table(self) -> None:
        probe = subprocess.run(
            [self.nft_binary, "list", "table", "inet", "classroomctl"],
            capture_output=True,
            text=True,
            check=False,
        )
        if probe.returncode == 0:
            delete_result = subprocess.run(
                [self.nft_binary, "delete", "table", "inet", "classroomctl"],
                capture_output=True,
                text=True,
                check=False,
            )
            if delete_result.returncode != 0:
                logger.error("nft delete table failed: %s", delete_result.stderr.strip())
                raise RuntimeError(f"nft delete table failed: {delete_result.stderr.strip()}")
            logger.info("Deleted existing managed nftables table before re-apply")
            return

        stderr = probe.stderr.strip()
        if "No such file or directory" in stderr:
            logger.info("Managed nftables table does not exist yet, applying fresh table")
            return

        logger.error("nft table probe failed: %s", stderr)
        raise RuntimeError(f"nft table probe failed: {stderr}")


def render_nftables_ruleset(policies: list[ClassroomPolicy], internal_cidrs: list[str], app_settings: Settings) -> str:
    # One managed nftables table contains both the classroom forward policy and,
    # when Squid is enabled, the local redirect into the web proxy.
    proxy_redirect_enabled = app_settings.webfilter_backend == "squid"
    safe_internal_cidrs = (
        normalize_internal_allowed_cidrs(",".join(internal_cidrs)) if internal_cidrs else []
    )
    lines = [
        "# Managed by Classroom Internet Control",
        "table inet classroomctl {",
    ]
    for policy in policies:
        if policy.resolved_ipv4:
            lines.extend(
                [
                    f"  set classroom_{policy.classroom_id}_allow_v4 {{",
                    "    type ipv4_addr",
                    "    elements = { " + ", ".join(policy.resolved_ipv4) + " }",
                    "  }",
                ]
            )
    if proxy_redirect_enabled:
        lines.extend(
            [
                "  chain classroom_prerouting {",
                "    type nat hook prerouting priority dstnat; policy accept;",
            ]
        )
        for policy in policies:
            if policy.internet_state != "INTERNET_OFF":
                continue
            lines.append(f"    # redirect {config_comment(policy.classroom_name)} ({policy.subnet_cidr}) to local squid")
            if safe_internal_cidrs:
                lines.append(
                    f"    ip saddr {policy.subnet_cidr} ip daddr {{ " + ", ".join(safe_internal_cidrs) + " } return"
                )
            lines.append(
                f"    ip saddr {policy.subnet_cidr} tcp dport 80 redirect to :{app_settings.squid_http_port}"
            )
            lines.append(
                f"    ip saddr {policy.subnet_cidr} tcp dport 443 redirect to :{app_settings.squid_https_port}"
            )
        lines.extend(
            [
                "  }",
                "  chain classroom_input {",
                "    type filter hook input priority filter; policy accept;",
            ]
        )
        for policy in policies:
            lines.append(
                f"    ip saddr {policy.subnet_cidr} tcp dport {{ {app_settings.squid_http_port}, {app_settings.squid_https_port} }} accept"
            )
        lines.append("  }")
    lines.extend(
        [
            "  chain classroom_forward {",
            "    type filter hook forward priority filter; policy accept;",
        ]
    )
    for policy in policies:
        lines.append(f"    # {config_comment(policy.classroom_name)} ({policy.subnet_cidr})")
        if safe_internal_cidrs:
            lines.append(
                f"    ip saddr {policy.subnet_cidr} ip daddr {{ " + ", ".join(safe_internal_cidrs) + " } accept"
            )
        if policy.internet_state == "INTERNET_ON":
            lines.append(f"    ip saddr {policy.subnet_cidr} accept")
        else:
            if policy.resolved_ipv4 and not proxy_redirect_enabled:
                lines.append(f"    ip saddr {policy.subnet_cidr} ip daddr @classroom_{policy.classroom_id}_allow_v4 accept")
            lines.append(f"    ip saddr {policy.subnet_cidr} drop")
    lines.extend(["  }", "}"])
    return "\n".join(lines) + "\n"


def build_firewall_backend(app_settings: Settings) -> FirewallBackend:
    if app_settings.firewall_backend == "nftables":
        return NftablesFirewallBackend(app_settings)
    return DryRunFirewallBackend(app_settings)
