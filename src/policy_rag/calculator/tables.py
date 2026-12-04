"""The printed tables the calculator reads: cells of schema policy_sql (migration 003), chosen by column and keys.

``SqlTables`` reads them from the database; ``MemoryTables`` holds rows in memory (tests, and a policy whose tables
are given as data). Both answer the same two questions: the value of one cell, and the values printed in a column.
"""
from __future__ import annotations

import re
from decimal import Decimal
from typing import Dict, Iterable, List, Mapping, Optional

_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")
_COLUMNS_SQL = """
SELECT c.relname, a.attname
  FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE n.nspname = 'policy_sql' AND c.relkind IN ('r', 'v', 'm') AND a.attnum > 0 AND NOT a.attisdropped"""


class TableError(LookupError):
    """A table or column the rule file names does not exist, or a cell is printed more than once."""


def _number(value):
    if value is None or isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    return value


class MemoryTables:
    """Printed tables as rows in memory: {table: [{column: value, ...}, ...]}."""

    def __init__(self, tables: Mapping[str, Iterable[Mapping]]):
        self.tables = {t: [dict(r) for r in rows] for t, rows in tables.items()}

    def _rows(self, table, where) -> List[dict]:
        if table not in self.tables:
            raise TableError(f"no table {table!r}")
        return [r for r in self.tables[table] if all(r.get(k) == v for k, v in where.items())]

    def cell(self, table: str, column: str, where: Mapping) -> Optional[Decimal]:
        """The value printed in ``column`` on the one row ``where`` chooses (None: no such row, or nothing printed)."""
        rows = self._rows(table, where)
        if len(rows) > 1:
            raise TableError(f"{table}: {len(rows)} rows for {dict(where)}")
        return _number(rows[0].get(column)) if rows else None

    def column(self, table: str, column: str, where: Mapping) -> List:
        """The values printed in ``column`` on the rows ``where`` chooses (in no particular order)."""
        return [r.get(column) for r in self._rows(table, where)]


class SqlTables:
    """The printed tables of the database's active version (schema policy_sql), read through ``database.Database``."""

    def __init__(self, db):
        self.db = db
        self._columns: Optional[Dict[str, set]] = None

    def _check(self, table, names):
        if self._columns is None:
            self._columns = {}
            for t, c in self.db.query(_COLUMNS_SQL):
                self._columns.setdefault(t, set()).add(c)
        if table not in self._columns:
            raise TableError(f"no table {table!r} in schema policy_sql")
        for n in names:
            if n not in self._columns[table] or not _IDENT.match(n):
                raise TableError(f"no column {n!r} in policy_sql.{table}")

    def _select(self, table, column, where):
        self._check(table, [column, *where])
        cond = " AND ".join(f'"{k}" = %s' for k in where) or "TRUE"
        return self.db.query(f'SELECT "{column}" FROM policy_sql."{table}" WHERE {cond} ORDER BY 1',
                             tuple(where.values()))

    def cell(self, table: str, column: str, where: Mapping) -> Optional[Decimal]:
        rows = self._select(table, column, where)
        if len(rows) > 1:
            raise TableError(f"{table}: {len(rows)} rows for {dict(where)}")
        return _number(rows[0][0]) if rows else None

    def column(self, table: str, column: str, where: Mapping) -> List:
        return [r[0] for r in self._select(table, column, where)]
