"""How many model-answered questions each person has asked today.

Kept apart from the audit log on purpose: an administrator may clear the log, and that
must not give everyone a fresh daily allowance.
"""

from typing import Protocol

from psycopg import sql

from tracevault.db.postgres import run


class Usage(Protocol):
    def used_today(self, user_id: str) -> int: ...

    def add(self, user_id: str) -> None: ...


class MemoryUsage:
    """Counts in a dictionary, for tests. Never resets by itself."""

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    def used_today(self, user_id: str) -> int:
        return self.counts.get(user_id, 0)

    def add(self, user_id: str) -> None:
        self.counts[user_id] = self.counts.get(user_id, 0) + 1


_TODAY = sql.SQL("(now() AT TIME ZONE 'utc')::date")


class PostgresUsage:
    def __init__(self, conninfo: str, table: str = "usage_daily") -> None:
        self._conninfo = conninfo
        self._table = sql.Identifier(table)

    def ensure_schema(self) -> None:
        run(
            self._conninfo,
            sql.SQL(
                """CREATE TABLE IF NOT EXISTS {} (
                    user_id   text NOT NULL,
                    day       date NOT NULL,
                    questions integer NOT NULL DEFAULT 0,
                    PRIMARY KEY (user_id, day)
                )"""
            ).format(self._table),
        )

    def drop_schema(self) -> None:
        run(self._conninfo, sql.SQL("DROP TABLE IF EXISTS {}").format(self._table))

    def used_today(self, user_id: str) -> int:
        rows = run(
            self._conninfo,
            sql.SQL("SELECT questions FROM {} WHERE user_id = %s AND day = {}").format(
                self._table, _TODAY
            ),
            (user_id,),
        )
        return rows[0]["questions"] if rows else 0

    def add(self, user_id: str) -> None:
        run(
            self._conninfo,
            sql.SQL(
                """INSERT INTO {table} AS u (user_id, day, questions) VALUES (%s, {today}, 1)
                   ON CONFLICT (user_id, day) DO UPDATE SET questions = u.questions + 1"""
            ).format(table=self._table, today=_TODAY),
            (user_id,),
        )
