"""The audit log: who did what, and what the system did about it.

Rows are only ever added. Answers are not stored, because they quote documents; the codes
of the documents that were read are enough to reconstruct what a person was given.
"""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Literal, Protocol

from psycopg import sql

from tracevault.db.postgres import run

Event = Literal[
    "ask",
    "login",
    "login_failed",
    "logout",
    "password_changed",
    "user_added",
    "user_changed",
    "password_reset",
    "audit_cleared",
    "lens",
    "evals_run",
]
Outcome = Literal["answered", "not_found", "blocked", "cached", "limited", "error"]
View = Literal["all", "questions", "blocked", "flagged", "sign_ins", "admin"]

SIGN_IN_EVENTS = ("login", "login_failed", "logout", "password_changed")
ADMIN_EVENTS = (
    "user_added",
    "user_changed",
    "password_reset",
    "audit_cleared",
    "lens",
    "evals_run",
)


@dataclass(frozen=True)
class AuditEntry:
    user_id: str
    event: Event
    role: str | None = None
    department: str | None = None
    question: str | None = None
    detail: str | None = None  # what an administrator did, in words
    outcome: Outcome | None = None
    documents: tuple[str, ...] = ()  # read by the model for this question
    flags: tuple[str, ...] = ()
    model_calls: int = 0
    duration_ms: int = 0
    at: datetime = field(default_factory=lambda: datetime.now(UTC))


class AuditLog(Protocol):
    def record(self, entry: AuditEntry) -> None: ...

    def recent(self, view: View = "all", limit: int = 100) -> list[AuditEntry]: ...

    def clear(self, older_than: datetime | None = None) -> int:
        """Remove history (all of it, or what is older than this) and return how many rows."""
        ...


def _in_view(entry: AuditEntry, view: View) -> bool:
    return {
        "all": True,
        "questions": entry.event == "ask",
        "blocked": entry.outcome == "blocked",
        "flagged": bool(entry.flags),
        "sign_ins": entry.event in SIGN_IN_EVENTS,
        "admin": entry.event in ADMIN_EVENTS,
    }[view]


class MemoryAudit:
    """The log in a list, for tests."""

    def __init__(self) -> None:
        self.entries: list[AuditEntry] = []

    def record(self, entry: AuditEntry) -> None:
        self.entries.append(replace(entry))

    def recent(self, view: View = "all", limit: int = 100) -> list[AuditEntry]:
        return [e for e in reversed(self.entries) if _in_view(e, view)][:limit]

    def clear(self, older_than: datetime | None = None) -> int:
        keep = [e for e in self.entries if older_than is not None and e.at >= older_than]
        removed = len(self.entries) - len(keep)
        self.entries = keep
        return removed


# Fixed text chosen by name, so nothing from a request ever becomes part of the SQL.
_WHERE = {
    "all": sql.SQL("TRUE"),
    "questions": sql.SQL("event = 'ask'"),
    "blocked": sql.SQL("outcome = 'blocked'"),
    "flagged": sql.SQL("cardinality(flags) > 0"),
    "sign_ins": sql.SQL("event IN ('login', 'login_failed', 'logout', 'password_changed')"),
    "admin": sql.SQL(
        "event IN ('user_added', 'user_changed', 'password_reset', 'audit_cleared', "
        "'lens', 'evals_run')"
    ),
}
_COLUMNS = (
    "at",
    "user_id",
    "event",
    "role",
    "department",
    "question",
    "detail",
    "outcome",
    "documents",
    "flags",
    "model_calls",
    "duration_ms",
)


class PostgresAudit:
    def __init__(self, conninfo: str, table: str = "audit_log") -> None:
        self._conninfo = conninfo
        self._name = table
        self._table = sql.Identifier(table)
        self._columns = sql.SQL(", ").join(map(sql.Identifier, _COLUMNS))

    def ensure_schema(self) -> None:
        run(
            self._conninfo,
            sql.SQL(
                """CREATE TABLE IF NOT EXISTS {table} (
                    id          bigserial PRIMARY KEY,
                    at          timestamptz NOT NULL,
                    user_id     text NOT NULL,
                    event       text NOT NULL,
                    role        text,
                    department  text,
                    question    text,
                    detail      text,
                    outcome     text,
                    documents   text[] NOT NULL DEFAULT '{{}}',
                    flags       text[] NOT NULL DEFAULT '{{}}',
                    model_calls integer NOT NULL DEFAULT 0,
                    duration_ms integer NOT NULL DEFAULT 0
                )"""
            ).format(table=self._table),
        )
        run(
            self._conninfo,
            sql.SQL("ALTER TABLE {} ADD COLUMN IF NOT EXISTS detail text").format(self._table),
        )
        run(
            self._conninfo,
            sql.SQL("CREATE INDEX IF NOT EXISTS {index} ON {table} (user_id, at)").format(
                index=sql.Identifier(f"{self._name}_user_at"), table=self._table
            ),
        )

    def drop_schema(self) -> None:
        run(self._conninfo, sql.SQL("DROP TABLE IF EXISTS {}").format(self._table))

    def record(self, entry: AuditEntry) -> None:
        values = [getattr(entry, name) for name in _COLUMNS]
        values = [list(v) if isinstance(v, tuple) else v for v in values]
        run(
            self._conninfo,
            sql.SQL("INSERT INTO {table} ({columns}) VALUES ({slots})").format(
                table=self._table,
                columns=self._columns,
                slots=sql.SQL(", ").join(sql.Placeholder() * len(_COLUMNS)),
            ),
            tuple(values),
        )

    def recent(self, view: View = "all", limit: int = 100) -> list[AuditEntry]:
        rows = run(
            self._conninfo,
            sql.SQL("SELECT {columns} FROM {table} WHERE {where} ORDER BY id DESC LIMIT %s").format(
                columns=self._columns, table=self._table, where=_WHERE[view]
            ),
            (limit,),
        )
        return [
            AuditEntry(
                **{**row, "documents": tuple(row["documents"]), "flags": tuple(row["flags"])}
            )
            for row in rows
        ]

    def clear(self, older_than: datetime | None = None) -> int:
        where = sql.SQL("at < %s") if older_than else sql.SQL("TRUE")
        rows = run(
            self._conninfo,
            sql.SQL(
                "WITH gone AS (DELETE FROM {} WHERE {} RETURNING 1) SELECT count(*) AS n FROM gone"
            ).format(self._table, where),
            (older_than,) if older_than else (),
        )
        return rows[0]["n"]
