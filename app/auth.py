from __future__ import annotations

import secrets
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError


password_hasher = PasswordHasher()
PASSWORD_MIN_LENGTH = 10


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def validate_password_strength(password: str) -> str:
    if len(password) < PASSWORD_MIN_LENGTH:
        raise ValueError(f"Passwort muss mindestens {PASSWORD_MIN_LENGTH} Zeichen lang sein.")
    if not any(character.isalpha() for character in password):
        raise ValueError("Passwort muss mindestens einen Buchstaben enthalten.")
    if not any(character.isdigit() for character in password):
        raise ValueError("Passwort muss mindestens eine Zahl enthalten.")
    return password


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)
