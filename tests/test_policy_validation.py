from __future__ import annotations

import pytest

from app.enums import WhitelistRuleType
from app.services.policy import normalize_whitelist_target, validate_subnet_cidr


def test_normalize_host_whitelist_target_without_scheme():
    target = normalize_whitelist_target("Example.ORG")

    assert target.rule_type == WhitelistRuleType.HOST
    assert target.normalized_target == "example.org"
    assert target.normalized_host == "example.org"


def test_normalize_url_prefix_keeps_path_query_and_port():
    target = normalize_whitelist_target(
        "https://Example.ORG:8443/course/1?view=student",
    )

    assert target.rule_type == WhitelistRuleType.URL_PREFIX
    assert target.normalized_target == "https://example.org:8443/course/1?view=student"
    assert target.normalized_host == "example.org"


def test_whitelist_target_rejects_path_without_scheme():
    with pytest.raises(ValueError, match="full URL"):
        normalize_whitelist_target("example.org/course/1")


def test_validate_subnet_cidr_normalizes_host_bits():
    assert validate_subnet_cidr("192.168.10.42/24") == "192.168.10.0/24"
