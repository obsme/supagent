"""Tables with known rows behind a real SQL engine (SQLite, in memory), in place of a Superset database: what the code asks is
run, not recognized. `install(monkeypatch, tables)`: {name: (columns, rows)}; a column named with a time holds datetimes."""
from __future__ import annotations

import contextlib
import datetime as dt
import re
import sqlite3


class Refused(Exception):
    pass


def install(monkeypatch, tables, refuse=()):
    """Every database of Superset answers from these tables; a statement that names one of `refuse` fails. Returns what was asked."""
    from supagent import sources as tools

    conn = sqlite3.connect(":memory:", check_same_thread=False, detect_types=sqlite3.PARSE_DECLTYPES)
    for name, (columns, rows) in tables.items():
        kinds = [("timestamp" if rows and isinstance(rows[0][i], dt.datetime) else "") for i in range(len(columns))]
        conn.execute(f'CREATE TABLE "{name}" (' + ", ".join(f'"{c}" {k}' for c, k in zip(columns, kinds)) + ")")
        conn.executemany(f'INSERT INTO "{name}" VALUES ({", ".join("?" * len(columns))})', rows)
    asked: list[str] = []

    class Cursor:
        def __init__(self):
            self._c = conn.cursor()

        def execute(self, sql, *args):
            asked.append(sql)
            if any(f'"{x}"' in sql for x in refuse):
                raise Refused("index_not_found_exception")
            sql = re.sub(r"\bCAST\(('[^']*') AS (?:TIMESTAMP|DATE)\)", r"\1", re.sub(r"\b(?:TIMESTAMP|DATE) (?=')", "", sql))
            return self._c.execute(sql, *args)                       # (SQLite writes them as text)

        def __getattr__(self, name):
            return getattr(self._c, name)

    class Connection:
        cursor = staticmethod(Cursor)

    @contextlib.contextmanager
    def opened(database, extract=False, max_rows=0):
        yield Connection()

    monkeypatch.setattr(tools, "_db_connection", opened)
    return asked
