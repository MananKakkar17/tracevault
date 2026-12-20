"""User accounts: where they are stored and what they look like.

Every value goes to Postgres as a query parameter, never pasted into the SQL text,
which is what prevents SQL injection.
"""

from dataclasses import dataclass, field, replace
from typing import Protocol

from psycopg import sql

from tracevault.db.postgres import UserStoreError as UserStoreError  # re-exported for callers
from tracevault.db.postgres import run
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
    must_change_password: bool = False  # set for new and reset accounts
    is_demo: bool = False  # a shared account for visitors: read-only, password cannot change

    @property
    def user(self) -> User:
        return User(self.user_id, self.role, self.department)


class UserStore(Protocol):
    def get(self, user_id: str) -> Account | None: ...

    def list(self) -> list[Account]: ...

    def upsert(self, account: Account) -> None: ...

    def create(self, account: Account) -> bool:
        """Add a new account. False if the name is taken."""
        ...

    def change(self, user_id: str, **fields) -> Account | None:
        """Change some of: role, department, is_active, password_hash, must_change_password.

        Always ends the account's existing sessions. None if there is no such account.
        """
        ...

    def revoke_tokens(self, user_id: str) -> None: ...


CHANGEABLE = ("role", "department", "is_active", "password_hash", "must_change_password")


class MemoryUsers:
    """Accounts in a dictionary, for tests."""

    def __init__(self, *accounts: Account) -> None:
        self.accounts = {account.user_id: account for account in accounts}

    def get(self, user_id: str) -> Account | None:
        return self.accounts.get(user_id)

    def list(self) -> list[Account]:
        return sorted(self.accounts.values(), key=lambda a: a.user_id)

    def upsert(self, account: Account) -> None:
        self.accounts[account.user_id] = account

    def create(self, account: Account) -> bool:
        if account.user_id in self.accounts:
            return False
        self.accounts[account.user_id] = account
        return True

    def change(self, user_id: str, **fields) -> Account | None:
        account = self.accounts.get(user_id)
        if account is None:
            return None
        if not set(fields) <= set(CHANGEABLE):
            raise ValueError("that field cannot be changed")
        self.accounts[user_id] = replace(account, token_version=account.token_version + 1, **fields)
        return self.accounts[user_id]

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
        return run(self._conninfo, query, params)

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
                    must_change_password boolean NOT NULL DEFAULT false,
                    is_demo       boolean NOT NULL DEFAULT false,
                    created_at    timestamptz NOT NULL DEFAULT now()
                )"""
            ).format(
                table=self._table,
                roles=_check("role", tuple(role.value for role in Role)),
                departments=_check("department", DEPARTMENTS),
            )
        )

        # A table made before this column existed gets it now.
        self._run(
            sql.SQL(
                "ALTER TABLE {} ADD COLUMN IF NOT EXISTS must_change_password "
                "boolean NOT NULL DEFAULT false"
            ).format(self._table)
        )
        self._run(
            sql.SQL(
                "ALTER TABLE {} ADD COLUMN IF NOT EXISTS is_demo boolean NOT NULL DEFAULT false"
            ).format(self._table)
        )

    def drop_schema(self) -> None:
        self._run(sql.SQL("DROP TABLE IF EXISTS {}").format(self._table))

    def get(self, user_id: str) -> Account | None:
        rows = self._run(
            sql.SQL("SELECT * FROM {} WHERE user_id = %s").format(self._table), (user_id,)
        )
        if not rows:
            return None
        return self._account(rows[0])

    @staticmethod
    def _account(row: dict) -> Account:
        return Account(
            user_id=row["user_id"],
            display_name=row["display_name"],
            role=Role(row["role"]),
            department=row["department"],
            password_hash=row["password_hash"],
            is_active=row["is_active"],
            token_version=row["token_version"],
            must_change_password=row["must_change_password"],
            is_demo=row["is_demo"],
        )

    def list(self) -> list[Account]:
        rows = self._run(sql.SQL("SELECT * FROM {} ORDER BY user_id").format(self._table))
        return [self._account(row) for row in rows]

    def create(self, account: Account) -> bool:
        rows = self._run(
            sql.SQL(
                """INSERT INTO {} (user_id, display_name, role, department, password_hash,
                                   is_active, must_change_password, is_demo)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (user_id) DO NOTHING RETURNING user_id"""
            ).format(self._table),
            (
                account.user_id,
                account.display_name,
                account.role.value,
                account.department,
                account.password_hash,
                account.is_active,
                account.must_change_password,
                account.is_demo,
            ),
        )
        return bool(rows)

    def change(self, user_id: str, **fields) -> Account | None:
        if not set(fields) <= set(CHANGEABLE):
            raise ValueError("that field cannot be changed")
        values = {k: (v.value if isinstance(v, Role) else v) for k, v in fields.items()}
        assignments = sql.SQL(", ").join(
            [sql.SQL("{} = %s").format(sql.Identifier(name)) for name in values]
            + [sql.SQL("token_version = token_version + 1")]
        )
        rows = self._run(
            sql.SQL("UPDATE {} SET {} WHERE user_id = %s RETURNING *").format(
                self._table, assignments
            ),
            (*values.values(), user_id),
        )
        return self._account(rows[0]) if rows else None

    def upsert(self, account: Account) -> None:
        """Create or update an account. Updating also ends its existing sessions."""
        self._run(
            sql.SQL(
                """INSERT INTO {table} AS existing
                   (user_id, display_name, role, department, password_hash, is_active,
                    must_change_password, is_demo)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (user_id) DO UPDATE SET
                     display_name = EXCLUDED.display_name,
                     role = EXCLUDED.role,
                     department = EXCLUDED.department,
                     password_hash = EXCLUDED.password_hash,
                     is_active = EXCLUDED.is_active,
                     must_change_password = EXCLUDED.must_change_password,
                     is_demo = EXCLUDED.is_demo,
                     token_version = existing.token_version + 1"""
            ).format(table=self._table),
            (
                account.user_id,
                account.display_name,
                account.role.value,
                account.department,
                account.password_hash,
                account.is_active,
                account.must_change_password,
                account.is_demo,
            ),
        )

    def revoke_tokens(self, user_id: str) -> None:
        self._run(
            sql.SQL("UPDATE {} SET token_version = token_version + 1 WHERE user_id = %s").format(
                self._table
            ),
            (user_id,),
        )
