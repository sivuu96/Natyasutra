"""Insights: the sales summary (with CSV export), catalogue health and visitors."""

from __future__ import annotations

import csv
import io
import re
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session

from app import reports, revenue
from app.content import ValidationError
from app.db import get_db
from app.forms import Field, parse_one
from app.models import Account, Contributor
from app.web import audit, page, require

router = APIRouter()


def _dates(date_from: str, date_to: str):
    """The typed From and To days, if any, made whole (reports.chosen_dates); (None, None) if none."""
    def one(name, value):
        try:
            return parse_one(Field(name, name, "date"), value)
        except ValidationError:
            return None
    return reports.chosen_dates(one("From", date_from), one("To", date_to)) or (None, None)


@router.get("/insights/sales", response_class=HTMLResponse)
def sales_summary(request: Request, period: str = "this_month", date_from: str = "", date_to: str = "",
                  tab: str = "sold", area: str = "", q: str = "", person: str = "",
                  me: Account = Depends(require("report.view")), db: Session = Depends(get_db)):
    """The overview, then three tabs that keep the chosen dates (thirteenth review, 2026-12-13): What sold
    (by area, then the items, filtered by area or name), Where customers are (a tree of places), and Earned
    by gurus and artists, where picking a person shows their classes sold in the same dates."""
    period = period if period in reports.PRESETS else "this_month"
    start, end = _dates(date_from, date_to)
    if start:
        period = "custom"
    elif period == "custom":
        period = "this_month"
    tab = tab if tab in reports.SUMMARY_TABS else "sold"
    summary = reports.sales_summary(db, period, start, end, tab)
    extra = {}
    if tab != "sold":
        area = q = ""
    else:
        q = q.strip()
        known = {a["key"] for a in summary["areas"]} | {r["area_key"] for r in summary["free_items"]}
        area = area if area in known else ""
        wanted = lambda r: ((not area or r["area_key"] == area)  # noqa: E731
                            and (not q or q.casefold() in r["item"].title.casefold()))
        extra = {"shown_items": [r for r in summary["items"] if wanted(r)],
                 "free_shown": [r for r in summary["free_items"] if wanted(r)]}
    chosen = None
    if tab == "gurus" and person.isdigit():
        chosen = db.get(Contributor, int(person))
    if chosen:
        current = summary["period"]
        dates = (current.start.date(), current.last_day)
        slices = revenue.person_slices(db, chosen.id, *dates)  # read once for the wheel and the classes
        extra.update(wheels=revenue.person_wheel(db, chosen.id, *dates, slices=slices),
                     person_classes=revenue.person_classes(db, chosen.id, *dates, slices=slices))
    keep = {"period": period, "date_from": date_from, "date_to": date_to}
    return page(request, "insights_sales.html", me=me, preset=period, date_from=date_from, date_to=date_to,
                PRESETS=reports.PRESETS, TABS=reports.SUMMARY_TABS, tab=tab, area=area, q=q, chosen=chosen,
                dates_qs=urlencode({k: v for k, v in keep.items() if v}), **summary, **extra)


FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
NUMBER = re.compile(r"[+-]?\d+(\.\d+)?")


def spreadsheet_safe(value):
    """A cell a spreadsheet won't run as a formula (CSV injection, review 2026-12-16): text that customers
    typed (a name, a city) and that starts with =, +, -, @, a tab or a return gets a ' in front, so Excel
    and Google Sheets show it as text. Numbers, a refund's -500.00 too, are left as they are."""
    if isinstance(value, str) and value.startswith(FORMULA_START) and not NUMBER.fullmatch(value):
        return "'" + value
    return value


@router.get("/insights/sales.csv")
def sales_export(request: Request, period: str = "this_month", date_from: str = "", date_to: str = "",
                 me: Account = Depends(require("report.export")), db: Session = Depends(get_db)):
    start, end = _dates(date_from, date_to)
    current, _ = reports.period_for("custom" if start else period if period in reports.PRESETS else "this_month",
                                    start, end)
    buffer = io.StringIO()
    csv.writer(buffer).writerows([spreadsheet_safe(cell) for cell in row] for row in reports.export_rows(db, current))
    audit(db, me, "report.export", "report", "sales", after={"from": current.start, "to": current.last_day})
    db.commit()
    name = f"natyasutra-sales-{current.start:%Y%m%d}-{current.last_day:%Y%m%d}.csv"
    return Response("﻿" + buffer.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/insights/catalogue", response_class=HTMLResponse)
def catalogue_health(request: Request, me: Account = Depends(require("report.view")), db: Session = Depends(get_db)):
    return page(request, "insights_catalogue.html", me=me, **reports.catalogue_health(db))


@router.get("/insights/visitors", response_class=HTMLResponse)
def visitors(request: Request, period: str = "7d", date_from: str = "", date_to: str = "",
             me: Account = Depends(require("report.view")), db: Session = Depends(get_db)):
    period = period if period in reports.PRESETS else "7d"
    start, end = _dates(date_from, date_to)
    if start:
        period = "custom"
    elif period == "custom":
        period = "7d"
    current, _ = reports.period_for(period, start, end)
    return page(request, "insights_visitors.html", me=me, preset=period, date_from=date_from, date_to=date_to,
                PRESETS=reports.PRESETS, period_obj=current, **reports.visitors(db, current))
