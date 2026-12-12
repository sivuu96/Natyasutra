"""Insights: the sales summary (with CSV export), catalogue health and visitors."""

from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session

from app import reports
from app.content import ValidationError
from app.db import get_db
from app.forms import Field, parse_one
from app.models import Account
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
                  me: Account = Depends(require("report.view")), db: Session = Depends(get_db)):
    period = period if period in reports.PRESETS else "this_month"
    start, end = _dates(date_from, date_to)
    if start:
        period = "custom"
    elif period == "custom":
        period = "this_month"
    summary = reports.sales_summary(db, period, start, end)
    return page(request, "insights_sales.html", me=me, preset=period, date_from=date_from, date_to=date_to,
                PRESETS=reports.PRESETS, **summary)


@router.get("/insights/sales.csv")
def sales_export(request: Request, period: str = "this_month", date_from: str = "", date_to: str = "",
                 me: Account = Depends(require("report.export")), db: Session = Depends(get_db)):
    start, end = _dates(date_from, date_to)
    current, _ = reports.period_for("custom" if start else period if period in reports.PRESETS else "this_month",
                                    start, end)
    buffer = io.StringIO()
    csv.writer(buffer).writerows(reports.export_rows(db, current))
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
