"""One way to run a query: values are always parameters, never pasted into the SQL."""

import psycopg
from psycopg import sql
from psycopg.rows import dict_row


class UserStoreError(RuntimeError):
    """The database could not be used."""


def run(conninfo: str, query: sql.Composable, params: tuple = ()) -> list[dict]:
    try:
        # One short connection per call: simple and fine for a demo. A pool comes later.
        with psycopg.connect(conninfo, row_factory=dict_row) as connection:
            cursor = connection.execute(query, params)
            return cursor.fetchall() if cursor.description else []
    except psycopg.OperationalError as exc:
        raise UserStoreError("could not reach Postgres") from exc
