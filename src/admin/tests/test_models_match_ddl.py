"""Every table and column the app maps must exist in db/ddl, with the same name.

The app's tests run on SQLite, built from the models, so a misspelt column would pass them and
fail only on MySQL. This test reads the real DDL and compares.
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "db"))

from migrate import DDL_DIR, split_statements  # noqa: E402

from app.models import Base  # noqa: E402

CREATE = re.compile(r"^CREATE TABLE (\w+)\s*\((.*)\)\s*ENGINE", re.I | re.S)
RENAME = re.compile(r"^RENAME TABLE\b(.*)$", re.I | re.S)
ALTER_ADD = re.compile(r"^ALTER TABLE (\w+)(.*)$", re.I | re.S)
NOT_COLUMN = ("PRIMARY", "UNIQUE", "KEY", "CONSTRAINT", "INDEX", "FOREIGN", "CHECK")


def ddl_columns() -> dict[str, set[str]]:
    tables: dict[str, set[str]] = {}
    for path in sorted(DDL_DIR.glob("*.sql")):
        for statement in split_statements(path.read_text(encoding="utf-8")):
            created = CREATE.match(statement)
            if created:
                columns = set()
                for line in created.group(2).splitlines():
                    line = line.split("--")[0].strip()
                    if not line or line.split()[0].upper() in NOT_COLUMN:
                        continue
                    columns.add(line.split()[0].strip("`"))
                tables[created.group(1)] = columns
                continue
            renamed = RENAME.match(statement)
            if renamed:
                for old_name, new_name in re.findall(r"(\w+)\s+TO\s+(\w+)", renamed.group(1), re.I):
                    tables[new_name] = tables.pop(old_name)
                continue
            altered = ALTER_ADD.match(statement)
            if altered:
                for column in re.findall(r"ADD COLUMN (\w+)", altered.group(2), re.I):
                    tables[altered.group(1)].add(column)
    return tables


def test_every_mapped_column_exists_in_the_ddl():
    ddl = ddl_columns()
    problems = []
    for table in Base.metadata.sorted_tables:
        if table.name not in ddl:
            problems.append(f"table {table.name} is not in the DDL")
            continue
        for column in table.columns:
            if column.name not in ddl[table.name]:
                problems.append(f"{table.name}.{column.name} is not in the DDL")
    assert not problems, "\n".join(problems)
