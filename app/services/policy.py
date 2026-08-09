from __future__ import annotations

import ipaddress
import logging
import re
import socket
import time
from dataclasses import asdict, dataclass
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import Settings
from app.enums import WhitelistRuleType
from app.models import Classroom, ClassroomWhitelistEntry, WhitelistTemplate, WhitelistTemplateEntry
from app.services.settings import get_internal_allowed_cidrs


logger = logging.getLogger(__name__)
HOST_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$", re.IGNORECASE)
BLOCKED_LOCAL_HOSTS = {"localhost", "localhost.localdomain"}


@dataclass(slots=True)
class ParsedWhitelistTarget:
    rule_type: WhitelistRuleType
    raw_value: str
    normalized_target: str
    normalized_host: str


@dataclass(slots=True)
class WhitelistPolicyRule:
    rule_type: str
    normalized_target: str
    normalized_host: str


@dataclass(slots=True)
class ClassroomPolicy:
    classroom_id: int
    classroom_name: str
    subnet_cidr: str
    internet_state: str
    whitelist_rules: list[WhitelistPolicyRule]
    allowed_hosts: list[str]
    resolved_ipv4: list[str]
    manual_override_until: str | None


def _normalize_host(host: str | None) -> str:
    if not host:
        raise ValueError("A valid domain or URL is required")
    normalized_host = host.rstrip(".").lower()
    if "*" in normalized_host:
        raise ValueError("Wildcard hosts are not supported")
    if normalized_host in BLOCKED_LOCAL_HOSTS:
        raise ValueError("Local or internal hosts belong in internal allowed CIDRs")
    try:
        normalized_host = normalized_host.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ValueError("Invalid hostname") from exc
    try:
        address = ipaddress.ip_address(normalized_host)
    except ValueError:
        address = None
    if address is not None:
        if address.version != 4:
            raise ValueError("The MVP currently supports IPv4 whitelist destinations only")
        if not address.is_global:
            raise ValueError("Local or internal IP addresses belong in internal allowed CIDRs")
        return str(address)
    labels = normalized_host.split(".")
    if len(normalized_host) > 253 or any(not HOST_LABEL_RE.match(label) for label in labels):
        raise ValueError("Invalid hostname")
    return normalized_host


def normalize_whitelist_target(value: str) -> ParsedWhitelistTarget:
    # Users may enter either a host or a full URL. We normalize both into one
    # predictable shape so validation, storage and Linux backends use the same data.
    raw = value.strip()
    if not raw:
        raise ValueError("Whitelist entry cannot be empty")

    contains_scheme = "://" in raw
    parsed = urlparse(raw if contains_scheme else f"https://{raw}")
    if contains_scheme and parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("Only http:// and https:// URLs are supported")
    if parsed.fragment:
        raise ValueError("URL fragments (#...) cannot be enforced")

    host = _normalize_host(parsed.hostname)
    if not contains_scheme:
        if parsed.path not in {"", "/"} or parsed.params or parsed.query:
            raise ValueError("Path-based rules require a full URL with http:// or https://")
        return ParsedWhitelistTarget(
            rule_type=WhitelistRuleType.HOST,
            raw_value=raw,
            normalized_target=host,
            normalized_host=host,
        )

    path = parsed.path or "/"
    if parsed.params:
        path = f"{path};{parsed.params}"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    port = f":{parsed.port}" if parsed.port else ""
    normalized_target = f"{parsed.scheme.lower()}://{host}{port}{path}"
    return ParsedWhitelistTarget(
        rule_type=WhitelistRuleType.URL_PREFIX,
        raw_value=raw,
        normalized_target=normalized_target,
        normalized_host=host,
    )


def validate_subnet_cidr(value: str) -> str:
    try:
        network = ipaddress.ip_network(value, strict=False)
    except ValueError as exc:
        raise ValueError("Invalid subnet CIDR") from exc
    if network.version != 4:
        raise ValueError("The MVP currently supports IPv4 classroom subnets only")
    return str(network)


_dns_cache: dict[str, tuple[list[str], float]] = {}
_DNS_CACHE_TTL_SECONDS = 300


def resolve_hostname_to_ipv4(hostname: str) -> list[str]:
    # DNS lookups are cached briefly because policy rebuilds can happen often
    # while a user is editing rooms, templates or settings.
    now = time.monotonic()
    cached = _dns_cache.get(hostname)
    if cached and (now - cached[1]) < _DNS_CACHE_TTL_SECONDS:
        return cached[0]
    try:
        results = socket.getaddrinfo(hostname, None, socket.AF_INET, socket.SOCK_STREAM)
    except socket.gaierror:
        logger.warning("DNS resolution failed for whitelist hostname %s", hostname)
        return cached[0] if cached else []
    addresses = sorted({address for result in results if _is_public_ipv4(address := result[4][0])})
    _dns_cache[hostname] = (addresses, now)
    return addresses


def _is_public_ipv4(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    return address.version == 4 and address.is_global


def _policy_rule_from_entry(entry: ClassroomWhitelistEntry | WhitelistTemplateEntry) -> WhitelistPolicyRule:
    normalized_target = getattr(entry, "normalized_target", None) or entry.normalized_host
    raw_rule_type = getattr(entry, "rule_type", WhitelistRuleType.HOST)
    rule_type = raw_rule_type.value if isinstance(raw_rule_type, WhitelistRuleType) else str(raw_rule_type)
    return WhitelistPolicyRule(
        rule_type=rule_type,
        normalized_target=normalized_target,
        normalized_host=entry.normalized_host,
    )


def effective_whitelist_rules(classroom: Classroom) -> list[WhitelistPolicyRule]:
    rules: dict[str, WhitelistPolicyRule] = {}
    for entry in classroom.whitelist_entries:
        rule = _policy_rule_from_entry(entry)
        rules.setdefault(rule.normalized_target, rule)
    for template in classroom.templates:
        for entry in template.entries:
            rule = _policy_rule_from_entry(entry)
            rules.setdefault(rule.normalized_target, rule)
    return sorted(rules.values(), key=lambda rule: (rule.rule_type, rule.normalized_target))


def effective_whitelist_hosts(classroom: Classroom) -> list[str]:
    return sorted({rule.normalized_host for rule in effective_whitelist_rules(classroom)})


def build_classroom_policies(session: Session, app_settings: Settings) -> tuple[list[ClassroomPolicy], list[str]]:
    # This is the handover from database state to Linux state: each classroom is
    # converted into one concrete policy object with resolved hosts and final rules.
    stmt = (
        select(Classroom)
        .options(
            selectinload(Classroom.whitelist_entries),
            selectinload(Classroom.templates).selectinload(WhitelistTemplate.entries),
        )
        .order_by(Classroom.name)
    )
    classrooms = session.scalars(stmt).unique().all()
    policies: list[ClassroomPolicy] = []
    for classroom in classrooms:
        try:
            subnet_cidr = validate_subnet_cidr(classroom.subnet_cidr)
        except ValueError:
            logger.warning("Skipping classroom %s due to invalid subnet %s", classroom.name, classroom.subnet_cidr)
            continue
        rules = effective_whitelist_rules(classroom)
        hosts = sorted({rule.normalized_host for rule in rules})
        resolved_ipv4 = sorted({ip for host in hosts for ip in resolve_hostname_to_ipv4(host)})
        policies.append(
            ClassroomPolicy(
                classroom_id=classroom.id,
                classroom_name=classroom.name,
                subnet_cidr=subnet_cidr,
                internet_state=classroom.internet_state.value,
                whitelist_rules=rules,
                allowed_hosts=hosts,
                resolved_ipv4=resolved_ipv4,
                manual_override_until=classroom.manual_override_until.isoformat() if classroom.manual_override_until else None,
            )
        )
    internal_cidrs = get_internal_allowed_cidrs(session, app_settings)
    return policies, internal_cidrs


def policy_snapshot(policies: list[ClassroomPolicy], internal_cidrs: list[str]) -> dict[str, object]:
    return {
        "internal_allowed_cidrs": internal_cidrs,
        "classrooms": [asdict(policy) for policy in policies],
    }
