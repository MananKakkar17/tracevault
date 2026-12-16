"""Signed session tokens (JWT).

A token says only WHO the caller is. Role and department are read from the database on
every request, so a demotion or deactivation takes effect immediately.
"""

from datetime import UTC, datetime, timedelta

import jwt

ALGORITHM = "HS256"  # pinned on decode, so a token cannot choose a weaker one (or none)
ISSUER = "tracevault"
AUDIENCE = "tracevault-web"


def create_token(
    secret: str, user_id: str, version: int, minutes: int, *, now: datetime | None = None
) -> str:
    issued = now or datetime.now(UTC)
    claims = {
        "sub": user_id,
        "ver": version,
        "iat": issued,
        "exp": issued + timedelta(minutes=minutes),
        "iss": ISSUER,
        "aud": AUDIENCE,
    }
    return jwt.encode(claims, secret, algorithm=ALGORITHM)


def read_token(secret: str, token: str) -> tuple[str, int] | None:
    """(user_id, version) if the signature, expiry, issuer and audience are all good."""
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={"require": ["sub", "ver", "iat", "exp", "iss", "aud"]},
        )
    except jwt.InvalidTokenError:
        return None
    return str(claims["sub"]), int(claims["ver"])
