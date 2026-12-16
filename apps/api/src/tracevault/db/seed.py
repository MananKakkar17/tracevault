"""Create the demo accounts.

    uv run python -m tracevault.db.seed --generate-secrets

With --generate-secrets, any missing login secret or demo password is created at random and
appended to .env. Nothing secret is printed: open .env to read your demo passwords.
"""

import argparse
import secrets
import sys
from pathlib import Path

from dotenv import dotenv_values

from tracevault.api.main import postgres_conninfo
from tracevault.auth.passwords import hash_password
from tracevault.core.settings import find_env_file, get_settings
from tracevault.db.users import Account, PostgresUsers, UserStore, UserStoreError
from tracevault.policy.demo_users import DEMO_USERS


def password_key(user_id: str) -> str:
    return f"DEMO_PASSWORD_{user_id.upper()}"


def wanted_values() -> dict[str, str]:
    """Settings a local development .env needs for login, with fresh random secrets."""
    values = {"JWT_SECRET": secrets.token_urlsafe(48)}
    values.update({password_key(u): secrets.token_urlsafe(12) for u in DEMO_USERS})
    # Plain http on this laptop: allow the cookie over http and show the /api/docs page.
    values.update({"COOKIE_SECURE": "false", "API_DOCS": "true"})
    return values


def add_missing(env_file: Path, wanted: dict[str, str]) -> list[str]:
    """Append only the keys that are not already there. Existing lines are never changed."""
    present = dotenv_values(env_file)
    missing = {key: value for key, value in wanted.items() if not present.get(key)}
    if missing:
        text = env_file.read_text(encoding="utf-8")
        prefix = "" if not text or text.endswith("\n") else "\n"
        lines = "".join(f"{key}={value}\n" for key, value in missing.items())
        with env_file.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(f"{prefix}\n# Added by tracevault.db.seed (local development)\n{lines}")
    return list(missing)


def seed(users: UserStore, passwords: dict[str, str | None]) -> list[str]:
    missing = [password_key(u) for u in DEMO_USERS if not passwords.get(password_key(u))]
    if missing:
        raise SystemExit(
            f"Missing in .env: {', '.join(missing)}. Run again with --generate-secrets"
        )
    for user_id, user in DEMO_USERS.items():
        users.upsert(
            Account(
                user_id=user_id,
                display_name=user_id.title(),
                role=user.role,
                department=user.department,
                password_hash=hash_password(passwords[password_key(user_id)]),
            )
        )
    return list(DEMO_USERS)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tracevault-seed")
    parser.add_argument("--generate-secrets", action="store_true")
    args = parser.parse_args(argv)

    env_file = find_env_file()
    if env_file is None:
        print("No .env file found", file=sys.stderr)
        return 2
    if args.generate_secrets:
        added = add_missing(env_file, wanted_values())
        print("added to .env:", ", ".join(added) if added else "nothing (all present)")

    users = PostgresUsers(postgres_conninfo(get_settings()))
    try:
        users.ensure_schema()
        names = seed(users, dotenv_values(env_file))
    except UserStoreError as exc:
        print(f"error: {exc}. Is Docker running?", file=sys.stderr)
        return 2
    print("demo accounts ready:", ", ".join(names))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
