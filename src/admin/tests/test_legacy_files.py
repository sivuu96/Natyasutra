"""Copying the old site's pictures (db/copy_legacy_files.py): each use gets its exact old file."""

import io
import json
import sys
import zipfile
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import select, text

from app.db import engine
from app.models import Contributor, ContributorProfile, Item, ItemMedia, Media
from app.uploads import FolderStorage, sized_key

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "db"))
import copy_legacy_files as copier  # noqa: E402

FILES = {  # the old site's uploads: the same name in different folders, different pictures
    "uploads/programme/cover_img/neela-varnam.jpg": (200, 0, 0),
    "uploads/programme/share_img/neela-varnam.jpg": (0, 0, 200),
    "uploads/freeclass/cover_img/neela-varnam.jpg": (0, 200, 0),
    "uploads/guru/profile_img/asha.jpg": (90, 90, 90),
    "uploads/guru/share_img/asha.jpg": (10, 10, 10),
}


def _jpeg(colour) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (1200, 600), colour).save(out, "JPEG")
    return out.getvalue()


def _item(db, kind, slug, legacy_table, legacy_id) -> Item:
    item = Item(kind=kind, slug=slug, title=slug.replace("-", " ").title(), status="published", visibility="public")
    db.add(item)
    db.flush()
    db.execute(text("UPDATE cnt_item SET legacy_table = :t, legacy_id = :i WHERE id = :id"),
               {"t": legacy_table, "i": legacy_id, "id": item.id})
    return item


@pytest.fixture
def old_site(db, tmp_path):
    with engine.begin() as conn:  # the load's own columns, which the app does not map
        conn.execute(text("ALTER TABLE cnt_item ADD COLUMN legacy_table VARCHAR(40)"))
        conn.execute(text("ALTER TABLE cnt_item ADD COLUMN legacy_id INTEGER"))
    course = _item(db, "collection", "neela-varnam", "tb_programme", 5)
    free = _item(db, "collection", "neela-varnam-free", "tb_freeclass", 7)
    photo = _item(db, "media", "programme-neela-varnam", "tb_programme.cover_image", 5)
    lost = _item(db, "media", "gallery-gone", "tb_picture", 9)
    db.add_all([Media(item_id=photo.id, media_type="photo", source="upload", storage_key="legacy/programme/neela-varnam.jpg"),
                Media(item_id=lost.id, media_type="photo", source="upload", storage_key="legacy/gallery/gone.jpg")])
    db.flush()
    db.add_all([ItemMedia(item_id=course.id, media_id=photo.id, role="cover", display_order=0),
                ItemMedia(item_id=course.id, media_id=photo.id, role="share", display_order=0),
                ItemMedia(item_id=free.id, media_id=photo.id, role="cover", display_order=0),
                ItemMedia(item_id=course.id, media_id=lost.id, role="home", display_order=0)])
    guru = Contributor(contributor_type="guru", display_name="Asha")
    db.add(guru)
    db.flush()
    db.add(ContributorProfile(contributor_id=guru.id, profile_image_key="legacy/guru/asha.jpg"))
    db.commit()
    archive = tmp_path / "uploads.zip"
    with zipfile.ZipFile(archive, "w") as z:
        for name, colour in FILES.items():
            z.writestr(name, _jpeg(colour))
    return {"course": course, "free": free, "photo": photo, "guru": guru, "zip": archive,
            "store": FolderStorage(tmp_path / "bucket", "secret")}


def _shown(db, item_id, role) -> Media:
    link = db.execute(select(ItemMedia).where(ItemMedia.item_id == item_id, ItemMedia.role == role)).scalar_one()
    return db.get(Media, link.media_id)


def test_a_dry_run_changes_nothing(db, old_site):
    report = copier.run(engine, copier.OldFiles(old_site["zip"]), None, apply=False)
    assert len(report["split"]) == 2 and len(report["copied"]) == 4
    db.expire_all()
    assert db.get(Media, old_site["photo"].id).storage_key == "legacy/programme/neela-varnam.jpg"
    assert not (old_site["zip"].parent / "bucket").exists()


def test_each_use_gets_its_own_old_picture_and_it_is_copied_once(db, old_site):
    store, files = old_site["store"], copier.OldFiles(old_site["zip"])
    report = copier.run(engine, files, store, apply=True)
    db.expire_all()
    course, free = old_site["course"].id, old_site["free"].id
    shown = {"course cover": _shown(db, course, "cover"), "course share": _shown(db, course, "share"),
             "free cover": _shown(db, free, "cover")}
    # The record keeps the picture it was made for; the other uses get records of their own.
    assert shown["course cover"].item_id == old_site["photo"].id
    assert {k: m.storage_key for k, m in shown.items()} == {
        "course cover": "legacy/programme/cover_img/neela-varnam.jpg",
        "course share": "legacy/programme/share_img/neela-varnam.jpg",
        "free cover": "legacy/freeclass/cover_img/neela-varnam.jpg"}
    assert len({m.item_id for m in shown.values()}) == 3
    for media in shown.values():
        assert (media.mime_type, media.width, media.height) == ("image/jpeg", 1200, 600)
        assert store.read(media.storage_key) == files.read(media.storage_key[len("legacy/"):])
        assert store.exists(sized_key(media.storage_key, 320))
    assert "(share)" in db.get(Item, shown["course share"].item_id).title
    assert db.get(ContributorProfile, old_site["guru"].id).profile_image_key == "legacy/guru/profile_img/asha.jpg"
    # A file the old site no longer has is listed with where it shows.
    gone = [m for m in report["missing"] if m["key"] == "legacy/gallery/gone.jpg"]
    assert gone and gone[0]["used_by"] == [f"collection {course} Neela Varnam (home)"]
    json.dumps(report)

    again = copier.run(engine, files, store, apply=True)
    assert (again["placed"], again["split"], again["copied"]) == ([], [], [])
    assert len(again["already_there"]) == 4
