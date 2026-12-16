"""Security review of 2026-12-16.

- Browsers don't offer earlier entries in the admin's forms (autocomplete="off" on every form), so on a
  shared computer one person's searches and typed customer details aren't suggested to the next. The
  sign-in boxes keep their own setting: the email as a username, the code as a one-time code.
- The sales CSV can't carry a formula into a spreadsheet (CSV injection): text starting with =, +, -, @,
  a tab or a return gets a ' in front; numbers are left alone."""

import csv
import io
import re
from pathlib import Path

from app.routes.insights import spreadsheet_safe
from tests.test_review14 import _class, _sell, _site_rates, boss, boss_client, heads  # noqa: F401

TEMPLATES = Path(__file__).resolve().parent.parent / "app" / "templates"


def test_every_form_turns_off_autocomplete():
    missing = [f"{path.name}: {tag[:60]}" for path in sorted(TEMPLATES.glob("*.html"))
               for tag in re.findall(r"<form\b[^\n]*", path.read_text(encoding="utf-8"))
               if 'autocomplete="off"' not in tag]
    assert missing == []


def test_the_sign_in_boxes_keep_their_own_setting(db):
    from fastapi.testclient import TestClient
    from app.main import app
    page = TestClient(app).get("/login").text
    assert '<form autocomplete="off"' in page and 'autocomplete="username"' in page


def test_spreadsheet_safe():
    for typed in ("=HYPERLINK(\"http://x\",\"y\")", "+1+1", "-2+3", "@SUM(A1)", "\tx", "\rx"):
        assert spreadsheet_safe(typed) == "'" + typed
    for kept in ("Meera", "meera@example.org", "-500.00", "+12", "1500", "", None, 12, "a=b"):
        assert spreadsheet_safe(kept) == kept


def test_the_sales_csv_shows_a_formula_as_text(db, refs, boss, heads, boss_client):
    _site_rates(db, boss, heads)
    cls = _class(db, boss, refs, "=1+1", teacher=refs["guru"])
    _sell(db, boss, cls, "=cmd@example.org")
    rows = list(csv.reader(io.StringIO(boss_client.get("/insights/sales.csv?period=this_month").text.lstrip("﻿"))))
    sale, = [row for row in rows[1:] if "'=1+1" in row]
    assert "'=cmd@example.org" in sale
    assert not any(cell.startswith(("=", "+", "@")) for row in rows for cell in row)
