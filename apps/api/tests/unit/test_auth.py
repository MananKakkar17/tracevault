"""Passwords, tokens, the attempt limiter and the .env helper."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from tracevault.auth.limiter import RateLimiter
from tracevault.auth.passwords import hash_password, verify_password
from tracevault.auth.tokens import AUDIENCE, ISSUER, create_token, read_token
from tracevault.db.seed import add_missing

SECRET = "s" * 40


def test_passwords_are_salted_and_only_the_right_one_verifies():
    first, second = hash_password("correct horse"), hash_password("correct horse")
    assert first != second and first.startswith("$argon2id$")
    assert verify_password("correct horse", first)
    assert not verify_password("wrong", first)
    assert not verify_password("correct horse", None), "unknown user"
    assert not verify_password("correct horse", "not-a-hash")


def test_a_token_round_trips():
    assert read_token(SECRET, create_token(SECRET, "asha", 3, 60)) == ("asha", 3)


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "not.a.token",
        create_token("another-secret-" * 3, "asha", 0, 60),
        create_token(SECRET, "asha", 0, 60, now=datetime.now(UTC) - timedelta(hours=2)),
    ],
    ids=["empty", "garbage", "other secret", "expired"],
)
def test_bad_tokens_are_rejected(bad):
    assert read_token(SECRET, bad) is None


def test_an_unsigned_or_wrong_audience_token_is_rejected():
    claims = {
        "sub": "dev",
        "ver": 0,
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": datetime.now(UTC),
        "exp": datetime.now(UTC) + timedelta(minutes=5),
    }
    assert read_token(SECRET, jwt.encode(claims, None, algorithm="none")) is None
    other = jwt.encode({**claims, "aud": "someone-else"}, SECRET, algorithm="HS256")
    assert read_token(SECRET, other) is None


def test_a_tampered_token_is_rejected():
    header, _, signature = create_token(SECRET, "asha", 0, 60).split(".")
    _, forged_body, _ = create_token(SECRET, "dev", 0, 60).split(".")
    assert read_token(SECRET, f"{header}.{forged_body}.{signature}") is None


def test_the_limiter_blocks_after_the_limit_and_recovers():
    now = [0.0]
    limiter = RateLimiter(limit=2, window_seconds=60, clock=lambda: now[0])
    assert limiter.hit("a") is None and limiter.hit("a") is None
    assert limiter.hit("a") == 60
    assert limiter.hit("b") is None, "keys are separate"
    now[0] = 61
    assert limiter.hit("a") is None
    limiter.reset("a")
    assert limiter.hit("a") is None


def test_add_missing_only_appends_new_keys(tmp_path):
    env = tmp_path / ".env"
    env.write_text("KEEP=original", encoding="utf-8")
    added = add_missing(env, {"KEEP": "replaced", "NEW": "value"})
    text = env.read_text(encoding="utf-8")
    assert added == ["NEW"]
    assert "KEEP=original\n" in text and "replaced" not in text and "NEW=value\n" in text
    assert add_missing(env, {"NEW": "other"}) == []
