"""Checks the schema files in db/ddl without a MySQL server.

- Every file splits into statements that start with CREATE, ALTER, INSERT or UPDATE (UPDATE only to
  correct seeded rows, such as a permission's description). DROP TABLE, and DELETE of seeded rows, only in a
  file named *_drop_*.sql. RENAME TABLE only in a file named *_rename_*.sql. The one setting a file may change is group_concat_max_len, for its own
  connection (db/migrate.py runs each file on one connection).
- Each table is created once, across all files.
- Each foreign key points at a table created in an earlier file, or earlier in the same file.
- Foreign key names are unique across the whole schema (MySQL requires this).
- If sqlglot is installed, every statement parses as MySQL.
- The 000_*.sql files are the baseline (db/tools/make_baseline.py); later files are numbered after the
  files it replaced, and only the baseline's seed file holds seed rows for the tables it seeds.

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
DROP = re.compile(r"^DROP TABLE (\w+)", re.I)
RENAME = re.compile(r"^RENAME TABLE\b", re.I)
RENAMED = re.compile(r"(\w+)\s+TO\s+(\w+)", re.I)


def statements_by_file():
    return {path.name: split_statements(path.read_text(encoding="utf-8")) for path in FILES}


def test_every_statement_is_a_schema_statement():
    for name, statements in statements_by_file().items():
        assert statements, f"{name} has no statements"
        for statement in statements:
            if re.fullmatch(r"SET SESSION group_concat_max_len = \d+", statement):
                continue
            allowed = "CREATE|ALTER|INSERT|UPDATE"
            if "_drop_" in name:
                allowed += "|DELETE|DROP TABLE"
            if "_rename_" in name:
                allowed += "|RENAME TABLE"
            assert re.match(rf"^({allowed})\b", statement, re.I), f"{name}: {statement[:60]!r}"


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
            elif DROP.match(statement):
                created.discard(DROP.match(statement).group(1))
            elif RENAME.match(statement):
                for old_name, new_name in RENAMED.findall(statement):
                    assert old_name in created, f"{name}: renames {old_name}, which does not exist yet"
                    created.discard(old_name)
                    created.add(new_name)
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


def _table_sql(table: str) -> str:
    for statements in statements_by_file().values():
        for statement in statements:
            match = CREATE.match(statement)
            if match and match.group(1) == table:
                return statement
    raise AssertionError(f"{table} is not created in any file")


def test_orders_carry_tax_on_the_order_and_on_each_line():
    order, line = _table_sql("txn_order"), _table_sql("txn_order_item")
    for column in ("tax_inr", "tax_usd"):
        assert column in order and column in line
    assert "tax_rate_percent" in line and "tax_label" in line


RETIRED = {"txn_coupon", "txn_coupon_item", "txn_coupon_account"}   # replaced by discounts (2026-12-09)


def test_retired_tables_are_not_used():
    """The coupon tables were replaced by discounts. No schema file, and no code, may use them, or
    txn_order.coupon_id."""
    for name, statements in statements_by_file().items():
        for statement in statements:
            for table in RETIRED:
                assert not re.search(rf"\b{table}\b", statement), f"{name} uses {table}"
    src = DDL_DIR.parents[1]
    for path in [*src.glob("admin/app/**/*.py"), *src.glob("admin/app/templates/**/*.html"), *src.glob("db/*.py")]:
        code = path.read_text(encoding="utf-8")
        for table in RETIRED:
            assert not re.search(rf"\b{table}\b", code), f"{path.relative_to(src)} uses {table}"
        assert not re.search(r'(?<!legacy_)\bcoupon_id\b', code), f"{path.relative_to(src)} uses coupon_id"


def _column_names(statement: str) -> set[str]:
    names: set[str] = set()
    for line in statement.splitlines()[1:]:
        line = line.strip()
        match = re.match(r"^(\w+)\s+(?:BIGINT|INT|SMALLINT|TINYINT|CHAR|VARCHAR|VARBINARY|DECIMAL|DATETIME|DATE|"
                         r"MEDIUMTEXT|LONGTEXT|TEXT|JSON|ENUM|DOUBLE|CHAR)\b", line, re.I)
        if match:
            names.add(match.group(1))
    return names


def test_foreign_key_and_key_columns_exist_in_their_own_table():
    """Catches a typo in a column name inside a FOREIGN KEY, UNIQUE KEY or KEY."""
    for name, statements in statements_by_file().items():
        for statement in statements:
            match = CREATE.match(statement)
            if not match:
                continue
            table, columns = match.group(1), _column_names(statement)
            for clause in re.findall(r"(?:FOREIGN KEY|UNIQUE KEY \w+|KEY \w+|PRIMARY KEY)\s*\(([^)]*)\)", statement):
                for column in (c.strip() for c in clause.split(",")):
                    assert column in columns, f"{name}: {table} uses unknown column {column!r}"


SEED_FILE = "000_11_seed.sql"
VALUE = re.compile(r"\s*(NULL|-?\d+(?:\.\d+)?|0x[0-9a-f]+|'(?:[^'\\]|''|\\.)*')\s*(,|\))", re.I)


def seed_rows() -> dict[str, list[dict]]:
    """The baseline's seed rows, by table, as dicts of Python values."""
    tables: dict[str, list[dict]] = {}
    for statement in split_statements((DDL_DIR / SEED_FILE).read_text(encoding="utf-8")):
        statement = statement.rstrip().rstrip(";")   # the file's last statement keeps its ';'
        head = re.match(r"INSERT INTO (\w+) \(([^)]*)\) VALUES\s*", statement)
        assert head, f"{SEED_FILE}: {statement[:60]!r} is not a plain INSERT"
        columns = [c.strip() for c in head.group(2).split(",")]
        rows, at = [], head.end()
        while at < len(statement):
            assert statement[at] == "(", statement[at:at + 60]
            at += 1
            values = []
            while True:
                match = VALUE.match(statement, at)
                assert match, f"{SEED_FILE}: can't read a value at {statement[at:at + 60]!r}"
                raw = match.group(1)
                if raw.upper() == "NULL":
                    values.append(None)
                elif raw.startswith("'"):
                    values.append(re.sub(r"\\(.)", lambda m: {"n": "\n"}.get(m.group(1), m.group(1)),
                                         raw[1:-1].replace("''", "'")))
                else:
                    values.append(raw)
                at = match.end()
                if match.group(2) == ")":
                    break
            rows.append(dict(zip(columns, values)))
            at = len(statement) if statement[at:].strip() == "" else statement.index("(", at)
        tables[head.group(1)] = rows
    return tables


def test_composer_seed_references_only_zones_layouts_and_blocks_that_exist():
    seed = seed_rows()
    zones = {r["code"] for r in seed["cms_zone"]}
    layouts = {r["id"]: r["code"] for r in seed["cms_layout"]}
    blocks = {r["id"]: r for r in seed["cms_block"]}
    assert len(zones) == 7 and len(layouts) == 8 and len(blocks) == 12
    for block in blocks.values():
        assert block["layout_id"] in layouts, f"block {block['slug']} uses an unknown layout"
        for zone in re.findall(r'"([a-z_]+)"', block["suited_zones"] or ""):
            assert zone in zones, f"block {block['slug']} uses unknown zone {zone}"
    for slot in seed["cms_block_slot"]:
        assert slot["block_id"] in blocks, f"slot {slot['slug']} is for an unknown block"


def test_cta_styles_cover_the_five_levels_once():
    assert sorted(r["aggressiveness"] for r in seed_rows()["cms_cta_style"]) == ["1", "2", "3", "4", "5"]


def test_archive_tables_keep_no_secrets():
    body = "\n".join(line for line in (DDL_DIR / "000_10_archive.sql").read_text(encoding="utf-8").splitlines()
                     if not line.startswith("--"))
    assert "CREATE TABLE cms_archive_admin" in body
    assert "password" not in body.lower(), "the archive must not keep password columns"
    assert not re.search(r"\b\w*_ip\b", body), "the archive must not keep IP address columns"
    assert "double" not in body.lower(), "money columns must be DECIMAL, not floating point"


def test_context_seed_has_the_full_lists_from_the_pdf():
    seed = seed_rows()
    assert [r["state_no"] for r in seed["dim_learning_state"]] == ["1", "2", "3", "4", "5", "6"]
    assert len(seed["dim_experience"]) == 6 and len(seed["dim_conversion_trigger"]) == 6
    dimensions = [r["code"] for r in seed["dim_intent_dimension"]]
    assert "experience" in dimensions and "journey_step" in dimensions and len(dimensions) == 10


def test_the_baseline_is_complete_and_later_files_come_after_it():
    from migrate import BASELINE_PREFIX, SQUASHED_UP_TO
    names = [path.name for path in FILES]
    baseline = [n for n in names if n.startswith(BASELINE_PREFIX)]
    assert baseline[-1] == SEED_FILE and names[:len(baseline)] == baseline
    for name in names[len(baseline):]:
        assert name > SQUASHED_UP_TO, f"{name}: new files are numbered after {SQUASHED_UP_TO}"
    assert set(seed_rows()) >= {"usr_permissions", "usr_policies", "usr_policy_permissions", "cms_zone"}


def test_there_is_no_second_signal_table_and_no_journey_step_table():
    """The PDF's ctx_signal is eng_events, and journey steps live in code (PDF sections 3.1 and 5.2)."""
    created = {m.group(1) for statements in statements_by_file().values() for s in statements
               if (m := CREATE.match(s))}
    assert "ctx_signal" not in created and "dim_journey_step" not in created
    assert "eng_events" in created


def test_no_statement_contains_an_accidental_bind_parameter():
    """migrate.py sends each statement through SQLAlchemy text(), which reads :word as a parameter."""
    from sqlalchemy import text

    for name, statements in statements_by_file().items():
        for statement in statements:
            params = list(text(statement)._bindparams)
            assert not params, f"{name}: {statement[:60]!r} contains bind parameters {params}"


def test_no_one_signs_in_with_a_password():
    """Customers sign in like admins, with a one-time code sent to their email (decided 2026-12-10). There is
    no password column or password permission, and nothing may bring them back."""
    for name, file_statements in statements_by_file().items():
        for statement in file_statements:
            assert "password" not in statement.lower(), f"{name} has passwords"
    src = DDL_DIR.parents[1]
    for path in [*src.glob("admin/app/**/*.py"), *src.glob("admin/app/templates/**/*.html")]:
        code = path.read_text(encoding="utf-8")
        assert not re.search(r"password_hash|password_reset", code), f"{path.relative_to(src)} uses passwords"


def test_renames_take_an_existing_table_to_a_free_name():
    tables: set[str] = set()
    for name, statements in statements_by_file().items():
        for statement in statements:
            created = CREATE.match(statement)
            if created:
                tables.add(created.group(1))
            elif DROP.match(statement):
                tables.discard(DROP.match(statement).group(1))
            elif RENAME.match(statement):
                for old_name, new_name in RENAMED.findall(statement):
                    assert old_name in tables, f"{name}: {old_name} does not exist"
                    assert new_name not in tables, f"{name}: {new_name} already exists"
                    tables.discard(old_name)
                    tables.add(new_name)


def test_the_five_clearer_names_are_in_place_and_the_old_ones_are_gone():
    renamed = {
        "usr_contributor_links": "usr_account_contributor",
        "usr_profiles": "usr_customer_profile",
        "usr_learner_profile": "usr_learner_model",
        "usr_profile_interest": "usr_learner_interest_score",
        "usr_account_interests": "usr_customer_interest",
    }
    seen = {}
    for statements in statements_by_file().values():
        for statement in statements:
            for old_name, new_name in (RENAMED.findall(statement) if RENAME.match(statement) else []):
                seen[old_name] = new_name
    assert seen == renamed
