"""Password hashing with Argon2id: slow on purpose, and salted automatically."""

import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()
# Checked when the username does not exist, so both cases take about the same time and the
# response time does not reveal which usernames are real.
_DUMMY_HASH = _hasher.hash("no-account-has-this-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, stored_hash: str | None) -> bool:
    try:
        _hasher.verify(stored_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return stored_hash is not None


MIN_LENGTH = 12
_COMMON = frozenset(
    "password123456 123456789012 qwertyuiop12 administrator iloveyou1234 letmein123456 "
    "welcome12345 changeme12345 helixora12345".split()
)


def new_temporary_password() -> str:
    """A random password for someone else to use once, then replace."""
    return secrets.token_urlsafe(12)


def password_problem(password: str, username: str) -> str | None:
    """Why this is not an acceptable new password, or None. Length matters more than mixing
    character types, and the most common choices are refused."""
    if len(password) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters."
    if len(password) > 128:
        return "Use at most 128 characters."
    lowered = password.lower()
    if username.lower() in lowered:
        return "Do not include your username."
    if lowered in _COMMON or len(set(lowered)) < 5:
        return "That password is too easy to guess."
    return None
