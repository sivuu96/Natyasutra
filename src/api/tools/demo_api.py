"""Serve the site API with the demo site (tests/demo_site.py) in memory, for running the website without the
real database:

    cd src/api && PYTHONPATH=.:../admin:../db python tools/demo_api.py     # http://127.0.0.1:8100

Then, in src/web, `SITE_API_URL=http://127.0.0.1:8100 npm run dev`. The pictures point at media.test, so they
don't load; everything else is what the real API sends."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

import uvicorn  # noqa: E402
from conftest import NOW, load_seed  # noqa: E402  (sets SITE_API_DATABASE_URL to an in-memory SQLite)
from demo_site import build  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app import models as m  # noqa: E402
from site_api import main  # noqa: E402
from site_api.db import engine  # noqa: E402

if __name__ == "__main__":
    m.Base.metadata.create_all(engine())
    with Session(engine(), expire_on_commit=False) as db:
        load_seed(db)
        build(db)
    main.app.dependency_overrides[main.get_now] = lambda: NOW
    uvicorn.run(main.app, host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8100)
