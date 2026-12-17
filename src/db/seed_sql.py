"""Read the rows of the INSERT ... VALUES statements in a schema file, without a MySQL server.

The schema tests use it to check seed rows as they are written (db/tests), and the admin's composer tests use it
to check the baseline page compositions in 058_page_composer.sql against app.fill_rules.
"""

from __future__ import annotations

import re
from pathlib import Path

from migrate import DDL_DIR, split_statements

HEAD = re.compile(r"INSERT INTO (\w+) \(([^)]*)\) VALUES\s*")
VALUE = re.compile(r"\s*(NULL|-?\d+(?:\.\d+)?|0x[0-9a-f]+|'(?:[^'\\]|''|\\.)*')\s*(,|\))", re.I)


def _unquote(raw: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"n": "\n"}.get(m.group(1), m.group(1)), raw[1:-1].replace("''", "'"))


def read_inserts(name: str, strict: bool = False) -> dict[str, list[dict]]:
    """The rows of each table's INSERT ... VALUES statements in db/ddl/``name``, as dicts of Python values
    (strings, or None for NULL; numbers stay as their text). Rows of several statements for one table are joined.
    Other statements are skipped, or with ``strict`` refused."""
    tables: dict[str, list[dict]] = {}
    for statement in split_statements((Path(DDL_DIR) / name).read_text(encoding="utf-8")):
        statement = statement.rstrip().rstrip(";")   # a file's last statement keeps its ';'
        head = HEAD.match(statement)
        if not head:
            assert not strict, f"{name}: {statement[:60]!r} is not a plain INSERT"
            continue
        for table, rows in read_statement(name, statement).items():
            tables.setdefault(table, []).extend(rows)
    return tables


UPDATE = re.compile(r"^UPDATE (\w+) SET (.+?) WHERE (\w+) = ('(?:[^']|'')*'|\d+)$", re.S)
ASSIGN = re.compile(r"\s*(\w+) = ('(?:[^'\\]|''|\\.)*'|NULL|-?\d+(?:\.\d+)?)\s*(?:,|$)", re.S)


def seed_state(*names: str) -> dict[str, list[dict]]:
    """The seed rows after the files ``names``, in order: their INSERT ... VALUES rows, with their simple UPDATEs
    (``UPDATE t SET a = 1, b = 'x' WHERE c = 'y'``) applied to the rows inserted before them. Enough to check
    seeded reference rows such as the composer's blocks and slots. An UPDATE of another form is refused, so a
    change the checks can't follow fails loudly."""
    tables: dict[str, list[dict]] = {}
    for name in names:
        for statement in split_statements((Path(DDL_DIR) / name).read_text(encoding="utf-8")):
            statement = statement.rstrip().rstrip(";")
            head = HEAD.match(statement)
            if head:
                for table, rows in read_statement(name, statement).items():
                    tables.setdefault(table, []).extend(rows)
                continue
            if not statement.upper().startswith("UPDATE"):
                continue
            match = UPDATE.match(statement)
            assert match, f"{name}: {statement[:80]!r} is not a simple UPDATE"
            table, sets, key, value = match.groups()
            changes, at = {}, 0
            while at < len(sets):
                part = ASSIGN.match(sets, at)
                assert part, f"{name}: can't read {sets[at:at + 60]!r}"
                raw = part.group(2)
                changes[part.group(1)] = None if raw == "NULL" else _unquote(raw) if raw.startswith("'") else raw
                at = part.end()
            value = _unquote(value) if value.startswith("'") else value
            hit = [row for row in tables.get(table, []) if row.get(key) == value]
            assert hit, f"{name}: UPDATE {table} WHERE {key} = {value} changes no seeded row"
            for row in hit:
                row.update(changes)
    return tables


def read_statement(name: str, statement: str) -> dict[str, list[dict]]:
    """The rows of one INSERT ... VALUES statement."""
    tables: dict[str, list[dict]] = {}
    head = HEAD.match(statement)
    columns = [c.strip() for c in head.group(2).split(",")]
    rows, at = [], head.end()
    while at < len(statement):
        assert statement[at] == "(", statement[at:at + 60]
        at += 1
        values: list = []
        while True:
            match = VALUE.match(statement, at)
            assert match, f"{name}: can't read a value at {statement[at:at + 60]!r}"
            raw = match.group(1)
            values.append(None if raw.upper() == "NULL" else _unquote(raw) if raw.startswith("'") else raw)
            at = match.end()
            if match.group(2) == ")":
                break
        rows.append(dict(zip(columns, values)))
        at = len(statement) if statement[at:].strip() == "" else statement.index("(", at)
    tables[head.group(1)] = rows
    return tables
