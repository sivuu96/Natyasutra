"""Checks the schema files in db/ddl without a MySQL server.

- Every file splits into statements that start with CREATE, ALTER or INSERT.
- Each table is created once, across all files.
- Each foreign key points at a table created in an earlier file, or earlier in the same file.
- Foreign key names are unique across the whole schema (MySQL requires this).
- If sqlglot is installed, every statement parses as MySQL.

Run from src/:  pytest db/tests -q
"""

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from migrate import DDL_DIR, split_statements  # noqa: E402

FILES = sorted(DDL_DIR.glob("*.sql"))
CREATE = re.compile(r"^CREATE TABLE (\w+)", re.I)
REFERENCES = re.compile(r"REFERENCES (\w+)")
FK_NAME = re.compile(r"CONSTRAINT (\w+) FOREIGN KEY")


def statements_by_file():
    return {path.name: split_statements(path.read_text(encoding="utf-8")) for path in FILES}


def test_every_statement_is_a_schema_statement():
    for name, statements in statements_by_file().items():
        assert statements, f"{name} has no statements"
        for statement in statements:
            assert re.match(r"^(CREATE|ALTER|INSERT)\b", statement, re.I), f"{name}: {statement[:60]!r}"


def test_each_table_is_created_once():
    seen: set[str] = set()
    for name, statements in statements_by_file().items():
        for statement in statements:
            match = CREATE.match(statement)
            if match:
                table = match.group(1)
                assert table not in seen, f"{name} creates {table} again"
                seen.add(table)


def test_foreign_keys_point_at_earlier_tables():
    created: set[str] = set()
    for name, statements in statements_by_file().items():
        for statement in statements:
            match = CREATE.match(statement)
            if match:
                table = match.group(1)
                for target in REFERENCES.findall(statement):
                    if target != table:
                        assert target in created, f"{name}: {table} references {target}, which is not created yet"
                created.add(table)
            elif statement.upper().startswith("ALTER TABLE"):
                for target in REFERENCES.findall(statement):
                    assert target in created, f"{name}: ALTER references {target}, which is not created yet"


def test_foreign_key_names_are_unique_across_the_schema():
    names: list[str] = []
    for statements in statements_by_file().values():
        for statement in statements:
            names.extend(FK_NAME.findall(statement))
    duplicates = {n for n in names if names.count(n) > 1}
    assert not duplicates, f"duplicate foreign key names: {sorted(duplicates)}"


def test_statements_parse_as_mysql():
    sqlglot = pytest.importorskip("sqlglot")
    for name, statements in statements_by_file().items():
        for statement in statements:
            try:
                sqlglot.parse_one(statement, read="mysql")
            except sqlglot.errors.ParseError as exc:
                pytest.fail(f"{name} does not parse as MySQL: {exc}\n{statement[:200]}")
