"""Audit every asset reference in the database: can the site show it, and does the file exist?

Read-only: it only SELECTs. For each column that holds a picture, video, audio or document (a storage key or a link),
it classifies every value the same way the site API does (src/api/site_api/content.py), and reports:

- ``ok``              shown on the site: a link, or a stored key under the CDN's prefixes (uploads/, legacy/, site/)
- ``present``         (with --bucket) the stored file is in the bucket; only shown in the detail, never a problem
- ``missing``         (with --bucket) a stored key whose object is not in the bucket
- ``bad_key``         a stored key the site API refuses (it doesn't match the key rule), so nothing is shown
- ``outside_cdn``     a stored key under a prefix the CDN doesn't serve, so the file can't be reached
- ``insecure``        an http:// link; the site API refuses it
- ``no_link``         a video with no usable YouTube, Vimeo or https link
- ``uploaded_video``  an uploaded video: the site can't play uploaded video files
- ``not_served``      an asset the site never shows yet (PDFs, audio, tracks, documents, quotes, artist pictures)
- ``empty``           a media row with neither a file nor a link
- ``dead_link``       (with --http) an external video link that doesn't answer

Usage (from src/):
  DATABASE_URL=mysql+pymysql://natya_readonly:…@127.0.0.1:3306/natyasutra?charset=utf8mb4 \
    python db/tools/audit_assets.py [--bucket NAME --region ap-southeast-1] [--http] [--csv problems.csv]

The exit code is 1 if any problem was found, so it can run in a check.
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy import MetaData, create_engine, select
from sqlalchemy.engine import Engine

# The same rules as the site API (src/api/site_api/content.py) and the admin (src/admin/app/fill_rules.py KEY).
KEY_RULE = re.compile(r"^(?![ /])(?!.*//)(?!.*(?:^|/)\.\.(?:/|$))(?!.*[ ]$)[^\x00-\x1f\x7f\\?#]+$")
SERVED_PREFIXES = ("uploads/", "legacy/", "site/")   # infra/ec2/README.md: what the CloudFront policy reads
YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
IMG_TAG = re.compile(r'<img[^>]+src="([^"]+)"', re.IGNORECASE)
MD_IMAGE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)")

# Columns that hold a picture (a stored key or a link) and are shown on the site.
PICTURE_COLUMNS = [
    ("dim_category", "share_image_key", "category share picture"),
    ("dim_level", "share_image_key", "level share picture"),
    ("dim_mudra_group", "image_key", "mudra group picture"),
    ("cnt_site_page", "share_image_key", "page share picture"),
    ("usr_contributor_profiles", "profile_image_key", "guru photo"),
    ("usr_contributor_profiles", "banner_image_key", "guru banner"),
    ("usr_contributor_profiles", "share_image_key", "guru share picture"),
]
# Columns that hold an asset the site never shows yet.
NOT_SERVED_COLUMNS = [
    ("cnt_article", "clipping_key", "press clipping (PDF)"),
    ("cnt_art_form_quote", "picture_key", "art form quote picture"),
    ("usr_contributor_picture", "image_key", "artist biography picture"),
    ("usr_contributor_categories", "profile_video_url", "guru profile video"),
]
# Text bodies that may embed pictures (<img src> and markdown images).
TEXT_COLUMNS = [
    ("cnt_content_section", "html_text"),
    ("cnt_content_section", "markdown_text"),
    ("usr_contributor_descriptions", "html_text"),
]
# Media types the site doesn't output yet.
NOT_SHOWN_TYPES = ("audio", "track", "document")


@dataclass
class Finding:
    table: str
    column: str
    row: str
    value: str
    status: str
    detail: str = ""


@dataclass
class Report:
    counts: Counter = field(default_factory=Counter)        # (table.column, status) -> n
    problems: list[Finding] = field(default_factory=list)

    def add(self, f: Finding) -> None:
        self.counts[(f"{f.table}.{f.column}", f.status)] += 1
        if f.status not in ("ok", "present", "not_served"):
            self.problems.append(f)


# ---------- classification (pure, tested) ----------

def classify_picture(value: str | None) -> tuple[str, str]:
    """(status, detail) for a picture value, as the site API would treat it, before any bucket check."""
    if not value:
        return "empty", ""
    if value.startswith("https://"):
        return "ok", "link"
    if value.startswith("http://"):
        return "insecure", "http link: the site API refuses it"
    if not KEY_RULE.match(value):
        return "bad_key", "the key has a path or character the site API refuses (?, #, backslash, control characters, .., //)"
    if not value.startswith(SERVED_PREFIXES):
        return "outside_cdn", f"not under {', '.join(SERVED_PREFIXES)}: the CDN can't serve it"
    return "ok", "stored"


def classify_video(source: str | None, ref: str | None, storage_key: str | None) -> tuple[str, str]:
    ref = (ref or "").strip()
    if source == "youtube" and YOUTUBE_ID.match(ref):
        return "ok", "youtube"
    if source == "vimeo" and ref.isdigit():
        return "ok", "vimeo"
    if ref.startswith("https://"):
        return "ok", "link"
    if storage_key:
        return "uploaded_video", "uploaded videos can't be played on the site"
    return "no_link", f"source {source!r} with no usable link"


def classify_text_image(src: str) -> tuple[str, str]:
    """An image inside a text body: a site path (/...) is fine; anything else is judged like a picture."""
    if src.startswith("/") and not src.startswith("//"):
        return "ok", "site path"
    return classify_picture(src)


def find_text_images(text: str) -> list[str]:
    return IMG_TAG.findall(text) + MD_IMAGE.findall(text)


# ---------- database reads ----------

def _rows(engine: Engine, meta: MetaData, table: str, column: str):
    """(primary key text, value) for every non-empty value in the column."""
    t = meta.tables[table]
    pk = list(t.primary_key.columns)
    with engine.connect() as conn:
        stmt = select(*pk, t.c[column]).where(t.c[column].is_not(None))
        for row in conn.execute(stmt):
            value = row[-1]
            if value is None or str(value).strip() == "":
                continue
            yield ",".join(f"{c.name}={row[i]}" for i, c in enumerate(pk)) or "?", value


def _has(meta: MetaData, table: str, column: str | None = None) -> bool:
    return table in meta.tables and (column is None or column in meta.tables[table].c)


def audit(engine: Engine, *, bucket: str | None = None, check_http: bool = False) -> Report:
    meta = MetaData()
    meta.reflect(bind=engine)
    report = Report()
    head = _head_checker(bucket) if bucket else None
    http = _http_checker() if check_http else None

    def file_check(value: str) -> tuple[str, str]:
        """Bucket check for a stored key that the site could show (only with --bucket)."""
        return head(value) if head else ("ok", "stored")

    for table, column, label in PICTURE_COLUMNS:
        if not _has(meta, table, column):
            continue
        for row, value in _rows(engine, meta, table, column):
            status, detail = classify_picture(value)
            if status == "ok" and detail == "stored":
                status, detail = file_check(value)
            report.add(Finding(table, column, row, value, status, f"{label}: {detail}".rstrip(": ")))

    for table, column, label in NOT_SERVED_COLUMNS:
        if not _has(meta, table, column):
            continue
        for row, value in _rows(engine, meta, table, column):
            if value.startswith("http"):
                status, detail = classify_picture(value)
                if status == "ok":
                    status, detail = "not_served", "a link, not shown on the site"
                report.add(Finding(table, column, row, value, status, f"{label}: {detail}"))
                continue
            status, detail = classify_picture(value)
            if status == "ok":
                # a valid file the site doesn't show yet: only a missing file is a problem
                status, detail = "not_served", "a file the site doesn't show yet"
                if head:
                    h_status, h_detail = head(value)
                    if h_status == "missing":
                        status, detail = "missing", h_detail
                    else:
                        detail += f"; {h_detail}"
            report.add(Finding(table, column, row, value, status, f"{label}: {detail}"))

    if _has(meta, "cnt_media"):
        for m in _media_rows(engine, meta):
            key = f"item_id={m.item_id}"
            if m.media_type == "video":
                status, detail = classify_video(m.source, m.external_ref, m.storage_key)
                report.add(Finding("cnt_media", "external_ref", key, m.external_ref or "", status,
                                   f"video ({m.source}): {detail}"))
                if http and status == "ok" and (m.external_ref or "").startswith("https://"):
                    err = http(m.external_ref)
                    if err:
                        report.add(Finding("cnt_media", "external_ref", key, m.external_ref, "dead_link", err))
                continue
            value = m.storage_key or m.external_ref
            if not value:
                report.add(Finding("cnt_media", "storage_key", key, "", "empty", f"{m.media_type}: no file or link"))
                continue
            status, detail = classify_picture(value)
            if m.media_type in NOT_SHOWN_TYPES:
                # The site has no player or download for these yet. Keep the problems the key itself has;
                # a valid file that the site can't show is "not_served", not a problem.
                if status == "ok":
                    status, detail = "not_served", "not shown on the site yet"
                    if head:
                        h_status, h_detail = file_check(value)
                        if h_status == "missing":
                            status, detail = "missing", h_detail
                        else:
                            detail = f"not shown on the site yet; {h_detail}"
                detail = f"{m.media_type}: {detail}"
            elif status == "ok" and detail == "stored":
                status, detail = file_check(value)
                detail = f"{m.media_type}: {detail}"
            else:
                detail = f"{m.media_type}: {detail}"
            report.add(Finding("cnt_media", "storage_key", key, value, status, detail))

    for table, column in TEXT_COLUMNS:
        if not _has(meta, table, column):
            continue
        for row, text in _rows(engine, meta, table, column):
            for src in find_text_images(text):
                status, detail = classify_text_image(src)
                report.add(Finding(table, f"{column} <img>", row, src, status, f"picture in text: {detail}"))
    return report


def _media_rows(engine: Engine, meta: MetaData):
    t = meta.tables["cnt_media"]
    with engine.connect() as conn:
        yield from conn.execute(select(t.c.item_id, t.c.media_type, t.c.source, t.c.external_ref, t.c.storage_key))


def _head_checker(bucket: str):
    import boto3
    from botocore.exceptions import ClientError
    client = boto3.client("s3", region_name=os.environ.get("AWS_REGION", "ap-southeast-1"))

    def head(key: str) -> tuple[str, str]:
        try:
            client.head_object(Bucket=bucket, Key=key)
            return "present", "in the bucket"
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in ("404", "NoSuchKey", "NotFound"):
                return "missing", "not in the bucket"
            return "missing", f"can't be read ({code})"
    return head


def _http_checker():
    import httpx

    def check(url: str) -> str:
        try:
            r = httpx.head(url, follow_redirects=True, timeout=10)
            if r.status_code >= 400:
                return f"answered {r.status_code}"
        except httpx.HTTPError as exc:
            return f"no answer ({type(exc).__name__})"
        return ""
    return check


def print_report(report: Report) -> None:
    print(f"{'column':45} {'status':16} rows")
    for (col, status), n in sorted(report.counts.items()):
        print(f"{col:45} {status:16} {n}")
    if report.problems:
        print(f"\n{len(report.problems)} problem reference(s):")
        for f in report.problems[:200]:
            print(f"  [{f.status}] {f.table}.{f.column} {f.row}: {f.value}  ({f.detail})")
        if len(report.problems) > 200:
            print(f"  ... and {len(report.problems) - 200} more (use --csv)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL"))
    parser.add_argument("--bucket", help="check each stored key exists in this S3 bucket (needs AWS credentials)")
    parser.add_argument("--region", default="ap-southeast-1")
    parser.add_argument("--http", action="store_true", help="check each external video link answers")
    parser.add_argument("--csv", help="write every problem reference to this CSV file")
    args = parser.parse_args(argv)
    if not args.database_url:
        parser.error("give --database-url or set DATABASE_URL")
    os.environ.setdefault("AWS_REGION", args.region)
    engine = create_engine(args.database_url)
    report = audit(engine, bucket=args.bucket, check_http=args.http)
    print_report(report)
    if args.csv:
        with open(args.csv, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["table", "column", "row", "value", "status", "detail"])
            for p in report.problems:
                w.writerow([p.table, p.column, p.row, p.value, p.status, p.detail])
    return 1 if report.problems else 0


if __name__ == "__main__":
    sys.exit(main())
