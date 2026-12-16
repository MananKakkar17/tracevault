"""User accounts: where they are stored and what they look like.

Every value goes to Postgres as a query parameter, never pasted into the SQL text,
which is what prevents SQL injection.
"""

from dataclasses import dataclass, field, replace
from typing import Protocol

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from tracevault.policy.models import DEPARTMENTS, Role, User


@dataclass(frozen=True)
class Account:
    user_id: str
    display_name: str
    role: Role
    department: str
    password_hash: str = field(repr=False)  # keep hashes out of logs
    is_active: bool = True
    token_version: int = 0  # raising it makes every token issued before invalid

    @property
    def user(self) -> User:
        return User(self.user_id, self.role, self.department)


class UserStoreError(RuntimeError):
    """The account database could not be used."""


class UserStore(Protocol):
    def get(self, user_id: str) -> Account | None: ...

    def upsert(self, account: Account) -> None: ...

    def revoke_tokens(self, user_id: str) -> None: ...


class MemoryUsers:
    """Accounts in a dictionary, for tests."""

    def __init__(self, *accounts: Account) -> None:
        self.accounts = {account.user_id: account for account in accounts}

    def get(self, user_id: str) -> Account | None:
        return self.accounts.get(user_id)

    def upsert(self, account: Account) -> None:
        self.accounts[account.user_id] = account

    def revoke_tokens(self, user_id: str) -> None:
        account = self.accounts[user_id]
        self.accounts[user_id] = replace(account, token_version=account.token_version + 1)


def _check(column: str, values: tuple[str, ...]) -> sql.Composable:
    allowed = sql.SQL(", ").join(sql.Literal(value) for value in values)
    return sql.SQL("CHECK ({} IN ({}))").format(sql.Identifier(column), allowed)


class PostgresUsers:
    def __init__(self, conninfo: str, table: str = "users") -> None:
        self._conninfo = conninfo
        self._table = sql.Identifier(table)

    def _run(self, query: sql.Composable, params: tuple = ()) -> list[dict]:
        try:
            # One short connection per call: simple and fine for a demo. A pool comes later.
            with psycopg.connect(self._conninfo, row_factory=dict_row) as connection:
                cursor = connection.execute(query, params)
                return cursor.fetchall() if cursor.description else []
        except psycopg.OperationalError as exc:
            raise UserStoreError("could not reach Postgres") from exc

    def ensure_schema(self) -> None:
        self._run(
            sql.SQL(
                """CREATE TABLE IF NOT EXISTS {table} (
                    user_id       text PRIMARY KEY,
                    display_name  text NOT NULL,
                    role          text NOT NULL {roles},
                    department    text NOT NULL {departments},
                    password_hash text NOT NULL,
                    is_active     boolean NOT NULL DEFAULT true,
                    token_version integer NOT NULL DEFAULT 0,
                    created_at    timestamptz NOT NULL DEFAULT now()
                )"""
            ).format(
                table=self._table,
                roles=_check("role", tuple(role.value for role in Role)),
                departments=_check("department", DEPARTMENTS),
            )
        )

    def drop_schema(self) -> None:
        self._run(sql.SQL("DROP TABLE IF EXISTS {}").format(self._table))

    def get(self, user_id: str) -> Account | None:
        rows = self._run(
            sql.SQL("SELECT * FROM {} WHERE user_id = %s").format(self._table), (user_id,)
        )
        if not rows:
            return None
        row = rows[0]
        return Account(
            user_id=row["user_id"],
            display_name=row["display_name"],
            role=Role(row["role"]),
            department=row["department"],
            password_hash=row["password_hash"],
            is_active=row["is_active"],
            token_version=row["token_version"],
        )

    def upsert(self, account: Account) -> None:
        """Create or update an account. Updating also ends its existing sessions."""
        self._run(
            sql.SQL(
                """INSERT INTO {table} AS existing
                   (user_id, display_name, role, department, password_hash, is_active)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   ON CONFLICT (user_id) DO UPDATE SET
                     display_name = EXCLUDED.display_name,
                     role = EXCLUDED.role,
                     department = EXCLUDED.department,
                     password_hash = EXCLUDED.password_hash,
                     is_active = EXCLUDED.is_active,
                     token_version = existing.token_version + 1"""
            ).format(table=self._table),
            (
                account.user_id,
                account.display_name,
                account.role.value,
                account.department,
                account.password_hash,
                account.is_active,
            ),
        )

    def revoke_tokens(self, user_id: str) -> None:
        self._run(
            sql.SQL("UPDATE {} SET token_version = token_version + 1 WHERE user_id = %s").format(
                self._table
            ),
            (user_id,),
        )
