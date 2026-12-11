"""Writes the baseline schema files (db/ddl/000_*.sql): the whole schema as it stands, one file per area,
then the seed rows. Used to squash many migration files into one starting point (first done 2026-12-11,
replacing 001-047; those are in git under the tag before-squash).

Usage (from the src/ folder):
    1. Build an empty database from the files to squash:   DATABASE_URL=<empty db> python db/migrate.py
    2. Write the baseline from it:  python db/tools/make_baseline.py <that db's URL> [--comments-from db/ddl]
    3. Delete the squashed files, set SQUASHED_UP_TO in db/migrate.py to the last of them, and check that
       an empty database built from the baseline matches the one from step 1 (SHOW CREATE TABLE).

Each table keeps the explanation written above it, and the notes on its columns, in the files it was made
and changed in (--comments-from). Seed rows are the rows the files themselves put in reference tables;
rows that came from data (tags from the old site) are left out, because they are not reference data.
"""

from __future__ import annotations

import argparse
import datetime as dt
import decimal
import re
import sys
from collections import defaultdict
from pathlib import Path

from sqlalchemy import create_engine, text

DDL_DIR = Path(__file__).resolve().parents[1] / "ddl"

# (file, title, what it holds); a table goes in the first area whose test it passes
AREAS = [
    ("000_01_reference.sql", "Reference lists", "Fixed lists the rest of the schema points at: art form "
     "categories, roles, sections, countries, languages and the visitor-context lists."),
    ("000_02_accounts.sql", "Accounts and access", "Sign-in accounts, one-time codes, roles, permissions, "
     "policies, settings and the logs of sign-ins and admin actions."),
    ("000_03_visitors.sql", "Visitors", "Anonymous visitors and their visits, before and after they sign in."),
    ("000_04_people.sql", "People", "Artists and gurus (contributors), customer profiles and bank accounts."),
    ("000_05_content.sql", "Content", "Everything published: items (classes, albums, articles, pages, "
     "media), their collections, prices, tags, pictures, people and the change log."),
    ("000_06_shop.sql", "Shop", "Carts, orders, payments, refunds, access (entitlements), discounts and "
     "shipments."),
    ("000_07_revenue.sql", "Revenue", "How sales are split and paid: deduction heads, rates, class exceptions, "
     "revenue entries and payouts."),
    ("000_08_pages.sql", "Page builder", "Zones, layouts, blocks and their slots for composing pages."),
    ("000_09_engagement.sql", "Engagement", "Events, reviews, feedback and certificate downloads."),
    ("000_10_archive.sql", "Old site archive", "Copies of old-site tables that were not moved, kept for "
     "reference (no passwords and no IP addresses)."),
]
SEED_FILE = ("000_11_seed.sql", "Seed rows", "The reference rows the site starts with.")
NOT_SEED = {"cnt_tag", "schema_migrations"}
SKIP_SEED_COLUMNS = {"created_at", "updated_at"}
ACCESS = {"usr_accounts", "usr_account_roles", "usr_permissions", "usr_policies", "usr_policy_permissions",
          "usr_policy_assignments", "usr_policy_assignment_filters", "usr_login_pins", "usr_customer_session",
          "log_login_attempts", "log_admin_actions", "cfg_setting"}


def area_of(table: str) -> str:
    if table in ACCESS:
        return "000_02_accounts.sql"
    if table == "dim_level_tag":                       # points at cnt_tag
        return "000_05_content.sql"
    if table.startswith("dim_"):
        return "000_01_reference.sql"
    if table.startswith("ctx_"):
        return "000_03_visitors.sql"
    if table.startswith("usr_"):
        return "000_04_people.sql"
    if table.startswith(("cnt_", "prd_")) or table == "log_content_changes":
        return "000_05_content.sql"
    if table.startswith("txn_") or table == "log_order_status":
        return "000_06_shop.sql"
    if table.startswith("rev_"):
        return "000_07_revenue.sql"
    if table.startswith("cms_archive_"):
        return "000_10_archive.sql"
    if table.startswith("cms_"):
        return "000_08_pages.sql"
    if table.startswith("eng_"):
        return "000_09_engagement.sql"
    raise SystemExit(f"No area for table {table}: add it to AREAS in db/tools/make_baseline.py")


# ---------- the explanations in the old files ----------

STATEMENT_START = re.compile(r"^(CREATE TABLE|ALTER TABLE)\s+(\w+)", re.I)


def old_notes(folder: Path) -> tuple[dict[str, list[str]], dict[str, dict[str, str]]]:
    """Per table: the comment blocks right above its CREATE TABLE and ALTER TABLEs, and the comments on its
    columns inside CREATE TABLE. Files that only drop things are left out."""
    above: dict[str, list[str]] = defaultdict(list)
    columns: dict[str, dict[str, str]] = defaultdict(dict)
    for path in sorted(folder.glob("*.sql")):
        if "_drop_" in path.name or path.name.startswith("000_"):
            continue
        block: list[str] = []          # comment lines right above the next statement
        recent: list[str] = []         # every comment line since the last statement, blank lines and all
        inside: str | None = None
        last: str | None = None        # the column whose note a deeper-indented comment line goes on with
        pending: list[str] = []        # comment lines standing above a column: they are about it
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.rstrip()
            stripped = line.strip()
            if inside:
                indent = len(line) - len(line.lstrip())
                if stripped.startswith("--"):
                    words = stripped[2:].strip()
                    if last and indent > 4:
                        columns[inside][last] = (columns[inside].get(last, "") + " " + words).strip()
                    else:
                        pending.append(words)
                elif stripped:
                    name = stripped.split()[0].strip("(,")
                    own = line.split("--", 1)[1].strip() if "--" in line else ""
                    note = " ".join(pending + ([own] if own else []))
                    if name.upper() in ("PRIMARY", "UNIQUE", "KEY", "CONSTRAINT", "INDEX", ")", "FOREIGN", "CHECK"):
                        last = None
                    else:
                        if note:
                            columns[inside].setdefault(name, note)
                        last = name
                    pending = []
                if stripped.endswith(";"):
                    inside, last, pending = None, None, []
                continue
            if stripped.startswith("--"):
                words = stripped[2:].rstrip()[1:] if stripped[2:3] == " " else stripped[2:].rstrip()
                block.append(words)
                recent.append(words)
                continue
            match = STATEMENT_START.match(stripped)
            if match:
                table, create = match.group(2), match.group(1).upper().startswith("CREATE")
                if create and block:
                    above[table].append("\n".join(block).strip("\n"))
                elif not create and re.search(rf"\b{table}\b", "\n".join(recent)):
                    note = "\n".join(recent).strip("\n")
                    if f"({path.name}) {note}" not in above[table]:
                        above[table].append(f"({path.name}) {note}")
                if create and not stripped.endswith(";"):
                    inside = table
                recent = []
            elif stripped:
                recent = []
            block = []
    return above, columns


# ---------- the schema as it stands ----------

def clean_create(ddl: str) -> str:
    ddl = ddl.replace("`", "")
    ddl = re.sub(r" AUTO_INCREMENT=\d+", "", ddl)
    return re.sub(r"_utf8mb4'", "'", ddl)


def order_tables(tables: list[str], deps: dict[str, set[str]]) -> list[str]:
    """Areas in order; inside an area, each table after the tables it points at."""
    rank = {name: i for i, (name, _, _) in enumerate(AREAS)}
    done: list[str] = []
    placed: set[str] = set()

    def place(table: str, trail: tuple[str, ...] = ()) -> None:
        if table in placed:
            return
        if table in trail:
            raise SystemExit(f"Foreign keys go round in a circle: {' -> '.join(trail + (table,))}")
        for target in sorted(deps.get(table, ())):
            if target != table:
                if rank[area_of(target)] > rank[area_of(table)]:
                    raise SystemExit(f"{table} ({area_of(table)}) points at {target} in a later area")
                place(target, trail + (table,))
        placed.add(table)
        done.append(table)

    for table in sorted(tables, key=lambda t: (rank[area_of(t)], t)):
        place(table)
    return sorted(done, key=lambda t: (rank[area_of(t)], done.index(t)))


def literal(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, decimal.Decimal, float)):
        return str(value)
    if isinstance(value, (dt.datetime, dt.date)):
        return f"'{value.isoformat(sep=' ') if isinstance(value, dt.datetime) else value.isoformat()}'"
    if isinstance(value, bytes):
        return "0x" + value.hex() if value else "''"
    text_value = str(value).replace("\\", "\\\\").replace("'", "''").replace("\n", "\\n")
    return "'" + re.sub(r":(?=\w)", r"\\:", text_value) + "'"   # \: so SQLAlchemy text() sees no parameter


def wrap(note: str, prefix: str = "-- ") -> list[str]:
    return [(prefix + line).rstrip() for line in note.splitlines()]


def render(url: str, notes_dir: Path | None) -> dict[str, str]:
    engine = create_engine(url)
    with engine.connect() as conn:
        tables = [t for (t,) in conn.execute(text("SHOW TABLES")).all() if t != "schema_migrations"]
        deps: dict[str, set[str]] = defaultdict(set)
        for table, target in conn.execute(text(
                "SELECT table_name, referenced_table_name FROM information_schema.key_column_usage "
                "WHERE table_schema = DATABASE() AND referenced_table_name IS NOT NULL")).all():
            deps[table].add(target)
        ordered = order_tables(tables, deps)
        creates = {t: clean_create(conn.execute(text(f"SHOW CREATE TABLE `{t}`")).one()[1]) for t in ordered}
        seeds = {}
        for table in ordered:
            if table in NOT_SEED:
                continue
            result = conn.execute(text(f"SELECT * FROM `{table}`"))
            rows = result.all()
            if rows:
                keep = [i for i, c in enumerate(result.keys()) if c not in SKIP_SEED_COLUMNS]
                seeds[table] = ([list(result.keys())[i] for i in keep], [[row[i] for i in keep] for row in rows])
    above, column_notes = old_notes(notes_dir) if notes_dir else ({}, {})

    today = dt.date.today().isoformat()
    files: dict[str, list[str]] = {}
    for name, title, about in AREAS + [SEED_FILE]:
        files[name] = [f"-- {title}. {about}", f"-- Part of the baseline schema written by db/tools/make_baseline.py "
                       f"on {today}. A note marked (NNN_name.sql) is from that older file, in git under the tag",
                       "-- before-squash.", ""]
    for table in ordered:
        out = files[area_of(table)]
        for note in above.get(table, []):
            out += wrap(note)
        live_columns = set(re.findall(r"^\s+(\w+) ", creates[table], re.M))
        notes = {c: n for c, n in column_notes.get(table, {}).items() if c in live_columns}
        if notes:
            out.append("-- Columns:")
            out += [f"--   {c}: {n}" for c, n in notes.items()]
        out += [creates[table] + ";", ""]
    seed_out = files[SEED_FILE[0]]
    for table, (columns, rows) in seeds.items():
        seed_out.append(f"INSERT INTO {table} ({', '.join(columns)}) VALUES")
        seed_out.append(",\n".join("  (" + ", ".join(literal(v) for v in row) + ")" for row in rows) + ";")
        seed_out.append("")
    return {name: "\n".join(lines).rstrip() + "\n" for name, lines in files.items()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("url", help="an empty database built from the files to squash")
    parser.add_argument("--comments-from", type=Path, default=DDL_DIR, help="the files to take explanations from")
    args = parser.parse_args()
    for name, body in render(args.url, args.comments_from).items():
        (DDL_DIR / name).write_text(body, encoding="utf-8", newline="\n")
        print("Wrote", name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
