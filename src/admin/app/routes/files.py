"""Uploading pictures (app/uploads.py): the upload form, and, on a developer's machine, the folder that
stands in for the bucket."""

from __future__ import annotations

import mimetypes

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app import uploads
from app.content import ValidationError
from app.db import get_db
from app.models import Account
from app.web import FormData, current_admin, posted

router = APIRouter()

# Anyone who can change a page with a picture on it may upload one.
EDITORS = {"programme.update", "contributor.update", "settings.manage", "composer.manage"}


@router.post("/uploads/start")
def upload_start(request: Request, form: FormData = Depends(posted), me: Account = Depends(current_admin)):
    if not EDITORS & request.state.perms:
        raise HTTPException(status_code=403, detail="You don't have permission to upload pictures.")
    try:
        answer = uploads.start(form.get("filename"), form.get("content_type"), form.get("size"))
    except ValidationError as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)
    return {"ok": True, **answer}


def _folder() -> uploads.FolderStorage:
    store = uploads.storage()
    if not isinstance(store, uploads.FolderStorage):
        raise HTTPException(status_code=404, detail="Not found.")
    return store


@router.post("/uploads/local")
async def upload_local(request: Request, me: Account = Depends(current_admin)):
    """What the bucket does with an upload, on a developer's machine."""
    store = _folder()
    form = await request.form()
    upload = form.get("file")
    if upload is None or not hasattr(upload, "read"):
        return JSONResponse({"ok": False, "message": "No file was sent."}, status_code=400)
    data = await upload.read(uploads.MAX_BYTES + 1)
    try:
        store.accept(form.get("policy"), form.get("signature"), data, form.get("Content-Type") or "")
    except (ValidationError, ValueError, KeyError) as exc:
        return JSONResponse({"ok": False, "message": str(exc) or "The upload form is not valid."}, status_code=400)
    return Response(status_code=204)


@router.get("/uploads/files/{key:path}")
def upload_file(key: str, me: Account = Depends(current_admin), db: Session = Depends(get_db)):
    store = _folder()
    try:
        data = store.read(key)
    except ValidationError:
        data = None
    if data is None:
        raise HTTPException(status_code=404, detail="Not found.")
    return Response(data, media_type=mimetypes.guess_type(key)[0] or "application/octet-stream")
