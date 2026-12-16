"""Password hashing with Argon2id: slow on purpose, and salted automatically."""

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
