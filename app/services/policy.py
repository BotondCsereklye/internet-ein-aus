from __future__ import annotations

import ipaddress
import logging
import re
import socket
from dataclasses import asdict, dataclass
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import Settings
from app.models import Classroom, WhitelistTemplate
from app.services.settings import get_internal_allowed_cidrs


logger = logging.getLogger(__name__)
HOST_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$", re.IGNORECASE)


@dataclass(slots=True)
class ClassroomPolicy:
    classroom_id: int
    classroom_name: str
    subnet_cidr: str
    internet_state: str
    allowed_hosts: list[str]
    resolved_ipv4: list[str]
    manual_override_until: str | None


def normalize_whitelist_target(value: str) -> str:
    raw = value.strip()
    if not raw:
        raise ValueError("Whitelist entry cannot be empty")

    parsed = urlparse(raw if "://" in raw else f"https://{raw}")
    host = parsed.hostname
    if not host:
        raise ValueError("A valid domain or URL is required")
    host = host.rstrip(".").lower()
    if "*" in host:
        raise ValueError("Wildcard hosts are not supported in the MVP")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ValueError("Invalid hostname") from exc

    labels = host.split(".")
    if len(host) > 253 or any(not HOST_LABEL_RE.match(label) for label in labels):
        raise ValueError("Invalid hostname")
    return host


def validate_subnet_cidr(value: str) -> str:
    try:
        network = ipaddress.ip_network(value, strict=False)
    except ValueError as exc:
        raise ValueError("Invalid subnet CIDR") from exc
    if network.version != 4:
        raise ValueError("The MVP currently supports IPv4 classroom subnets only")
    return str(network)


def resolve_hostname_to_ipv4(hostname: str) -> list[str]:
    try:
        results = socket.getaddrinfo(hostname, None, socket.AF_INET, socket.SOCK_STREAM)
    except socket.gaierror:
        logger.warning("DNS resolution failed for whitelist hostname %s", hostname)
        return []
    addresses = sorted({result[4][0] for result in results})
    return addresses


def effective_whitelist_hosts(classroom: Classroom) -> list[str]:
    hosts = {entry.normalized_host for entry in classroom.whitelist_entries}
    for template in classroom.templates:
        hosts.update(entry.normalized_host for entry in template.entries)
    return sorted(hosts)


def build_classroom_policies(session: Session, app_settings: Settings) -> tuple[list[ClassroomPolicy], list[str]]:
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
        hosts = effective_whitelist_hosts(classroom)
        resolved_ipv4 = sorted({ip for host in hosts for ip in resolve_hostname_to_ipv4(host)})
        policies.append(
            ClassroomPolicy(
                classroom_id=classroom.id,
                classroom_name=classroom.name,
                subnet_cidr=subnet_cidr,
                internet_state=classroom.internet_state.value,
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
