"""Serve the site API with the demo site (tests/demo_site.py) in memory, for running the website without the
real database:

    cd src/api && PYTHONPATH=.:../admin:../db python tools/demo_api.py     # http://127.0.0.1:8100

Then, in src/web, `SITE_API_URL=http://127.0.0.1:8100 npm run dev`. Everything is what the real API sends, except
that the pictures come from this server too: /demo-media/{key} draws a placeholder for any key. The mock intent
provider is on (SITE_API_INTENT=mock): open /visitor?state=ready_to_enrol on the website to see the site as one of
its visitor states."""

import hashlib
import os
import sys
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

import uvicorn  # noqa: E402
from conftest import NOW, load_seed  # noqa: E402  (sets SITE_API_DATABASE_URL to an in-memory SQLite)
from demo_site import build  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app import models as m  # noqa: E402
from fastapi import Response  # noqa: E402
from site_api import main  # noqa: E402
from site_api.config import get_settings  # noqa: E402
from site_api.db import engine  # noqa: E402


@main.app.get("/demo-media/{key:path}", include_in_schema=False)
def demo_picture(key: str) -> Response:
    """A placeholder for any stored picture: a colour from the key, and the file's name."""
    hue = int(hashlib.sha1(key.encode()).hexdigest()[:4], 16) % 360
    name = escape(Path(key).stem.replace("-", " ")[:40])
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 600" width="800" height="600">'
           f'<rect width="800" height="600" fill="hsl({hue} 55% 42%)"/>'
           f'<circle cx="640" cy="140" r="220" fill="hsl({(hue + 40) % 360} 60% 60%)" opacity=".35"/>'
           f'<text x="48" y="552" font-family="sans-serif" font-size="40" fill="#fff">{name}</text></svg>')
    return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=3600"})


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8100
    os.environ["SITE_API_MEDIA_BASE_URL"] = f"http://127.0.0.1:{port}/demo-media"
    os.environ.setdefault("SITE_API_INTENT", "mock")      # the six visitor states, for the website's /visitor
    get_settings.cache_clear()
    m.Base.metadata.create_all(engine())
    with Session(engine(), expire_on_commit=False) as db:
        load_seed(db)
        build(db)
    main.app.dependency_overrides[main.get_now] = lambda: NOW
    uvicorn.run(main.app, host="127.0.0.1", port=port)
