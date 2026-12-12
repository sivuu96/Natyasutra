"""Simple form definitions: one list of fields renders the form (templates/_forms.html) and checks
what was sent. Every message is written so an editor can act on it."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse

from app.content import ValidationError


@dataclass
class Field:
    name: str
    label: str
    kind: str = "text"   # text textarea int decimal bool choice multi date datetime email url json picture
    required: bool = False
    max: int | None = None           # characters for text, or the largest number
    min: float | None = None
    choices: dict = field(default_factory=dict)   # value -> label, for choice and multi
    help: str = ""
    placeholder: str = ""
    https_only: bool = True


def _text(raw) -> str:
    return (raw or "").strip() if isinstance(raw, str) else ""


def parse_one(f: Field, raw, raw_list: list[str] | None = None):
    label = f.label
    if f.kind == "bool":
        return raw in ("1", "on", "true", "yes")
    if f.kind == "multi":
        values = [v for v in (raw_list or []) if v in f.choices]
        if f.required and not values:
            raise ValidationError(f"Please choose at least one: {label.lower()}.")
        return values
    text = _text(raw)
    if not text:
        if f.required:
            raise ValidationError(f"Please fill in {label.lower()}.")
        return None
    if f.kind in ("text", "textarea", "email"):
        limit = f.max or (255 if f.kind != "textarea" else 5000)
        if len(text) > limit:
            raise ValidationError(f"{label} is too long. Keep it under {limit} characters.")
        if f.kind == "email" and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", text):
            raise ValidationError(f"{label} must be an email address, for example name@example.com.")
        return text.lower() if f.kind == "email" else text
    if f.kind == "picture":  # a link, or a picture uploaded from the computer (app/uploads.py)
        from app.uploads import picture_value
        return picture_value(text, label)
    if f.kind == "url":
        parsed = urlparse(text)
        allowed = ("https",) if f.https_only else ("https", "http")
        if parsed.scheme not in allowed or not parsed.netloc:
            raise ValidationError(f"{label} must be a full link starting with https://.")
        if len(text) > (f.max or 500):
            raise ValidationError(f"{label} is too long.")
        return text
    if f.kind == "length":  # minutes:seconds, such as 4:35 (or 1:02:09, or plain seconds)
        from app.fmt import parse_length
        try:
            return parse_length(text)
        except ValueError:
            raise ValidationError(f"{label} must be minutes and seconds, such as 4:35.") from None
    if f.kind == "int":
        if not re.fullmatch(r"-?\d+", text):
            raise ValidationError(f"{label} must be a whole number.")
        value = int(text)
        if f.min is not None and value < f.min:
            raise ValidationError(f"{label} must be at least {int(f.min)}.")
        if f.max is not None and value > f.max:
            raise ValidationError(f"{label} must be at most {f.max}.")
        return value
    if f.kind == "decimal":
        try:
            value = Decimal(text.replace(",", ""))
        except InvalidOperation:
            raise ValidationError(f"{label} must be a number, for example 1500 or 12.5.")
        if f.min is not None and value < Decimal(str(f.min)):
            raise ValidationError(f"{label} must be at least {f.min}.")
        if f.max is not None and value > Decimal(str(f.max)):
            raise ValidationError(f"{label} must be at most {f.max}.")
        return value
    if f.kind == "choice":
        if text not in {str(k) for k in f.choices}:
            raise ValidationError(f"Please choose {label.lower()} from the list.")
        for key in f.choices:
            if str(key) == text:
                return key
    if f.kind == "date":
        try:
            return datetime.strptime(text, "%Y-%m-%d").date()
        except ValueError:
            raise ValidationError(f"{label}: please enter a date, for example 2026-03-14.")
    if f.kind == "datetime":
        for pattern in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                return datetime.strptime(text, pattern)
            except ValueError:
                continue
        raise ValidationError(f"{label}: please enter a date and time.")
    if f.kind == "json":
        try:
            return json.loads(text)
        except ValueError:
            raise ValidationError(f"{label} is not valid. Check the brackets and quotes.")
    raise ValueError(f"unknown field kind {f.kind}")


def parse(fields: list[Field], form) -> dict:
    """form is a dict-like with .get and, for multi fields, .getlist."""
    result = {}
    for f in fields:
        raw_list = form.getlist(f.name) if f.kind == "multi" and hasattr(form, "getlist") else None
        result[f.name] = parse_one(f, form.get(f.name), raw_list)
    return result


def values_from(obj, fields: list[Field]) -> dict:
    values = {}
    for f in fields:
        value = getattr(obj, f.name, None) if obj is not None else None
        if f.kind == "json" and value is not None:
            value = json.dumps(value, ensure_ascii=False)
        values[f.name] = value
    return values


def as_text(value, kind: str) -> str:
    """The value shown in an input."""
    if value is None:
        return ""
    if kind == "datetime" and isinstance(value, datetime):
        return value.strftime("%Y-%m-%dT%H:%M")
    if kind == "length":
        from app.fmt import length
        return length(value)
    if kind == "date" and isinstance(value, (date, datetime)):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, Decimal):
        return format(value.normalize(), "f") if value == value.to_integral_value() else str(value)
    return str(value)


def apply(obj, data: dict) -> dict:
    """Set attributes and return {name: (before, after)} for the ones that changed."""
    changed = {}
    for name, value in data.items():
        before = getattr(obj, name, None)
        if _norm(before) != _norm(value):
            changed[name] = (before, value)
            setattr(obj, name, value)
    return changed


def _norm(value):
    if isinstance(value, Decimal):
        return value.normalize()
    if isinstance(value, float):
        return Decimal(str(value)).normalize()
    if value == "":
        return None
    return value
