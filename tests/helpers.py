from __future__ import annotations

import re

from fastapi.testclient import TestClient


def extract_csrf_token(html: str) -> str:
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    if not match:
        raise AssertionError("CSRF token not found in HTML response")
    return match.group(1)


def login_via_form(client: TestClient, username: str, password: str) -> None:
    response = client.get("/login")
    csrf_token = extract_csrf_token(response.text)
    result = client.post(
        "/login",
        data={"username": username, "password": password, "csrf_token": csrf_token},
        follow_redirects=True,
    )
    assert result.status_code == 200


def logout_via_form(client: TestClient) -> None:
    response = client.get("/account")
    csrf_token = extract_csrf_token(response.text)
    result = client.post(
        "/logout",
        data={"csrf_token": csrf_token},
        follow_redirects=True,
    )
    assert result.status_code == 200
