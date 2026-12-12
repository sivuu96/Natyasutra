"""Pictures uploaded from the admin's computer straight to file storage (review of 2026-12-09).

How an upload works:
1. The admin chooses a picture next to a picture's link field (an input marked data-upload).
2. The page asks POST /uploads/start for a short-lived upload form: a new key under uploads/ and the
   storage's signed fields, limited to that key, a picture type and MAX_BYTES.
3. The browser sends the file straight to the bucket (S3), not through the admin server.
4. The key goes into the link field, and the admin saves the form as usual. Saving claims it:
   claim() reads the file back, checks it is a picture, and writes the web sizes next to it.

Storage:
- S3 when MEDIA_BUCKET is set (on the server). The server's AWS role signs, so no key is stored.
  The bucket stays private; the admin shows pictures by short-lived links.
- On a developer's machine without MEDIA_BUCKET, a folder (MEDIA_DIR, default admin/.media) stands
  in for the bucket, with the same steps. In production without MEDIA_BUCKET, uploads are off.

Web sizes: the original is kept as uploaded; WIDTHS copies (no wider than the original) are written
as WebP at <key without extension>/w<width>.webp, so the site can choose one by name.
The old site's pictures, copied into the bucket once (a script now in git under the tag before-squash), sit under legacy/
with web sizes made the same way.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import time
import uuid
import warnings
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.config import get_settings
from app.content import ValidationError

TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
DOCUMENTS = {"application/pdf": "pdf"}  # a newspaper clipping on Media coverage (review, 2026-12-13)
MAX_BYTES = 20 * 1024 * 1024
WIDTHS = (320, 800, 1600)
UPLOADED, LEGACY = "uploads/", "legacy/"
LINK_EXPIRES = 600  # seconds to finish an upload
VIEW_EXPIRES = 3600


@dataclass
class Picture:
    key: str
    mime_type: str
    width: int
    height: int


# ---------- storage ----------

class S3Storage:
    def __init__(self, bucket: str, region: str):
        import boto3
        from botocore.config import Config
        self.bucket = bucket
        self.client = boto3.client("s3", region_name=region, config=Config(signature_version="s3v4"))

    def upload_form(self, key: str, content_type: str) -> dict:
        post = self.client.generate_presigned_post(
            self.bucket, key, Fields={"Content-Type": content_type},
            Conditions=[{"Content-Type": content_type}, ["content-length-range", 1, MAX_BYTES]],
            ExpiresIn=LINK_EXPIRES)
        return {"url": post["url"], "fields": post["fields"]}

    def read(self, key: str) -> bytes | None:
        from botocore.exceptions import ClientError
        try:
            return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read(MAX_BYTES + 1)
        except ClientError:  # missing (or, without s3:ListBucket, reported as forbidden)
            return None

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError:
            return False

    def write(self, key: str, data: bytes, content_type: str) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type,
                               CacheControl="public, max-age=31536000, immutable")

    def view_url(self, key: str) -> str:
        return self.client.generate_presigned_url("get_object", Params={"Bucket": self.bucket, "Key": key},
                                                  ExpiresIn=VIEW_EXPIRES)


class FolderStorage:
    """A folder standing in for the bucket on a developer's machine, and in tests."""

    def __init__(self, folder: Path, secret: str):
        self.folder, self.secret = folder, secret.encode()

    def _path(self, key: str) -> Path:
        path = (self.folder / key).resolve()
        if self.folder.resolve() not in path.parents:
            raise ValidationError("That is not a file in storage.")
        return path

    def sign(self, policy: str) -> str:
        return hmac.new(self.secret, policy.encode(), hashlib.sha256).hexdigest()

    def upload_form(self, key: str, content_type: str) -> dict:
        policy = base64.urlsafe_b64encode(json.dumps(
            {"key": key, "type": content_type, "expires": int(time.time()) + LINK_EXPIRES}).encode()).decode()
        return {"url": "/uploads/local",
                "fields": {"Content-Type": content_type, "policy": policy, "signature": self.sign(policy)}}

    def accept(self, policy: str, signature: str, data: bytes, content_type: str) -> None:
        """What S3 does with an upload form: check the signature, the time, the type and the size."""
        if not hmac.compare_digest(self.sign(policy or ""), signature or ""):
            raise ValidationError("The upload form is not valid.")
        rules = json.loads(base64.urlsafe_b64decode(policy.encode()))
        if rules["expires"] < time.time():
            raise ValidationError("The upload took too long. Please try again.")
        if content_type != rules["type"] or not 0 < len(data) <= MAX_BYTES:
            raise ValidationError("The file does not match the upload form.")
        path = self._path(rules["key"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def read(self, key: str) -> bytes | None:
        path = self._path(key)
        return path.read_bytes() if path.is_file() else None

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def write(self, key: str, data: bytes, content_type: str) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def view_url(self, key: str) -> str:
        return f"/uploads/files/{key}"


_s3: dict[tuple[str, str], S3Storage] = {}


def storage() -> S3Storage | FolderStorage | None:
    """The file storage, or None when uploads are off (production without MEDIA_BUCKET)."""
    settings = get_settings()
    if settings.media_bucket:
        index = (settings.media_bucket, settings.media_region)
        if index not in _s3:
            _s3[index] = S3Storage(*index)
        return _s3[index]
    if settings.app_env == "production":
        return None
    folder = Path(settings.media_dir) if settings.media_dir else Path(__file__).resolve().parents[1] / ".media"
    return FolderStorage(folder, settings.secret_key)


def enabled() -> bool:
    return storage() is not None


# ---------- an upload ----------

def start(filename: str | None, content_type: str | None, size: str | int | None) -> dict:
    """The upload form for one picture: where to send it, its signed fields, and its key."""
    store = storage()
    if store is None:
        raise ValidationError("Uploading is not set up on this server yet. Paste a link instead.")
    content_type = (content_type or "").lower()
    kinds = {**TYPES, **DOCUMENTS}
    if content_type not in kinds:
        raise ValidationError("Please choose a JPEG, PNG or WebP picture, or a PDF.")
    try:
        size = int(size or 0)
    except ValueError:
        size = 0
    if not 0 < size <= MAX_BYTES:
        raise ValidationError(f"Please choose a picture up to {MAX_BYTES // (1024 * 1024)} MB.")
    today = datetime.utcnow()
    key = f"{UPLOADED}{today:%Y/%m}/{uuid.uuid4().hex}.{kinds[content_type]}"
    return {"key": key, "name": (filename or "")[:120], **store.upload_form(key, content_type)}


def sized_key(key: str, width: int) -> str:
    return f"{key.rsplit('.', 1)[0]}/w{width}.webp"


def make_web_sizes(store, key: str, data: bytes) -> Picture:
    """Check that the file is a picture and write its web sizes. Returns its type and size."""
    from PIL import Image, ImageOps
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            image = Image.open(io.BytesIO(data))
            image.load()
        except Exception:
            raise ValidationError("That file is not a picture that can be read. Please upload a JPEG, PNG or WebP.")
    mime = Image.MIME.get(image.format or "", "")
    if mime not in TYPES:
        raise ValidationError("Please upload a JPEG, PNG or WebP picture.")
    image = ImageOps.exif_transpose(image)  # phone photos: the right way up
    width, height = image.size
    has_alpha = image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info)
    image = image.convert("RGBA" if has_alpha else "RGB")
    for target in WIDTHS:
        copy = image.copy()
        if width > target:
            copy.thumbnail((target, round(height * target / width)), Image.LANCZOS)
        out = io.BytesIO()
        copy.save(out, "WEBP", quality=82, method=4)  # saved without the camera's details (EXIF, location)
        store.write(sized_key(key, target), out.getvalue(), "image/webp")
    return Picture(key, mime, width, height)


def claim(key: str) -> Picture:
    """An uploaded picture is being saved into a form: check it and make its web sizes."""
    store = storage()
    if store is None:
        raise ValidationError("Uploading is not set up on this server yet. Paste a link instead.")
    if not key.startswith(UPLOADED) or ".." in key or len(key) > 500:
        raise ValidationError("That is not an uploaded picture.")
    data = store.read(key)
    if data is None:
        raise ValidationError("The uploaded picture was not found. Please upload it again.")
    if len(data) > MAX_BYTES:
        raise ValidationError(f"Please choose a picture up to {MAX_BYTES // (1024 * 1024)} MB.")
    return make_web_sizes(store, key, data)


def claim_document(key: str) -> str:
    """An uploaded PDF is being saved into a form: check that it is one. Returns its key."""
    store = storage()
    if store is None:
        raise ValidationError("Uploading is not set up on this server yet.")
    if not key.startswith(UPLOADED) or not key.endswith(".pdf") or ".." in key or len(key) > 500:
        raise ValidationError("That is not an uploaded PDF.")
    data = store.read(key)
    if data is None:
        raise ValidationError("The uploaded PDF was not found. Please upload it again.")
    if not data.startswith(b"%PDF") or len(data) > MAX_BYTES:
        raise ValidationError(f"Please upload a PDF of up to {MAX_BYTES // (1024 * 1024)} MB.")
    return key


def media_columns(picture: Picture) -> dict:
    """The cnt_media columns for an uploaded picture."""
    return {"source": "upload", "storage_key": picture.key, "external_ref": None, "mime_type": picture.mime_type,
            "width": picture.width, "height": picture.height}


def picture_value(value: str | None, label: str = "The picture") -> str | None:
    """A picture field's value: a link (https://), a new upload (claimed here), or a stored file."""
    value = (value or "").strip()
    if not value:
        return None
    if value.startswith(UPLOADED):
        return claim(value).key
    if value.startswith((LEGACY, "https://", "http://")):
        return value[:500]
    raise ValidationError(f"{label} must be a link starting with https://, or a picture uploaded from your computer.")


def view_url(key: str | None, width: int | None = None, check: bool = False) -> str | None:
    """A link to show a stored picture in the admin (short-lived on S3); None if storage is off.
    check: for an old site's file (legacy/), first make sure it was copied to storage."""
    if not key or not key.startswith((UPLOADED, LEGACY)):
        return key if key and key.startswith("https://") else None
    store = storage()
    if store is None:
        return None
    shown = sized_key(key, width) if width else key
    if check and key.startswith(LEGACY) and not store.exists(shown):
        return None
    return store.view_url(shown)
