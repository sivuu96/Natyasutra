"""One-off data change from the review of 2026-12-13: a pack of parts takes its class's place in access.

When Intermediate Lessons was sold as its two parts (12 Dec 2026), everyone who had the class was given the
pack and each part from that day, marked as given by hand, and kept the class's own access too. The review
asked for a clean substitution instead (as "Sell as parts" now does): every access to the class, past and
present, becomes access to the pack with the same start, end and order, and whoever has it now has each
part with those same dates and order.

For each class sold as parts (found in its history), this takes away the rows the switch made and moves the
class's access across, as app/bundles.substitute_access does. Each class's history gets a note under the
account given. A second run finds nothing to do.

Usage (from the src/ folder):
    DATABASE_URL=... python db/fixes/pack_access.py anitha@invis.in            # only says what it would do
    DATABASE_URL=... python db/fixes/pack_access.py anitha@invis.in --apply    # does it
"""

from __future__ import annotations

import os
import re
import sys
from datetime import timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "admin"))

from sqlalchemy import delete, select  # noqa: E402

from app import bundles  # noqa: E402
from app.content import log_change  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Account, ContentChange, Entitlement, Item  # noqa: E402


def switches(db) -> list[tuple[Item, Item, list[int], object]]:
    """(class, pack, part ids, when) for every class sold as parts, from the class's history."""
    found = []
    for change in db.execute(select(ContentChange).where(ContentChange.action == "archive")
                             .order_by(ContentChange.id)).scalars():
        made = re.match(r"bundle #(\d+)", str((change.after_json or {}).get("sold as parts") or ""))
        if not made:
            continue
        whole, pack = db.get(Item, change.item_id), db.get(Item, int(made.group(1)))
        if whole is None or pack is None:
            continue
        found.append((whole, pack, [part.id for _, part in bundles.classes(db, pack.id)], change.created_at))
    return found


def run(db, actor: Account, apply: bool) -> None:
    done = 0
    for whole, pack, part_ids, when in switches(db):
        holders = set(db.execute(select(Entitlement.account_id).where(Entitlement.item_id == whole.id)).scalars())
        # the rows the switch made: by hand, on the pack or a part, for someone who had the class, made then
        made = list(db.execute(select(Entitlement).where(
            Entitlement.item_id.in_([pack.id, *part_ids]), Entitlement.order_item_id.is_(None),
            Entitlement.account_id.in_(holders or [0]),
            Entitlement.created_at >= when - timedelta(seconds=2),
            Entitlement.created_at <= when + timedelta(seconds=2))).scalars())
        moving = db.execute(select(Entitlement).where(Entitlement.item_id == whole.id)).scalars().all()
        if not moving:
            continue
        print(f"  {whole.title} (#{whole.id}) -> pack #{pack.id}: {len(moving)} access rows move to the pack, "
              f"{len(made)} rows made on the switch day are replaced")
        if not apply:
            continue
        if made:
            db.execute(delete(Entitlement).where(Entitlement.id.in_([e.id for e in made])))
        now_holding = bundles.substitute_access(db, whole.id, pack.id, part_ids, _now())
        log_change(db, whole, actor, {"access": (f"{len(moving)} rows on this class",
                                                 f"moved to the pack #{pack.id}; {now_holding} people have it now")})
        db.commit()
        done += 1
    print(f"Classes whose access moved to their pack: {done}" if apply else "(nothing is changed until --apply)")


def _now():
    from app.sales import now
    return now()


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    apply = "--apply" in sys.argv
    if len(args) != 1 or not os.environ.get("DATABASE_URL"):
        sys.exit(__doc__)
    db = SessionLocal()
    actor = db.execute(select(Account).where(Account.email == args[0].strip().lower())).scalar_one_or_none()
    if actor is None:
        sys.exit(f"No account {args[0]}.")
    print("Changing:" if apply else "Would change (run with --apply to do it):")
    run(db, actor, apply)
    db.close()


if __name__ == "__main__":
    main()
