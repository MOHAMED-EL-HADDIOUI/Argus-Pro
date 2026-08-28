"""Probe: why does claims_in_window return both seeded claims?"""

import asyncio
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402
from tests.test_store import seed_two  # noqa: E402

from argus.store.db import Database  # noqa: E402
from argus.store.models import ClaimRow  # noqa: E402


async def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="argus-dbgstore-"))
    from tests.conftest import make_settings

    settings = make_settings(tmp)
    db = Database(settings)
    await db.init()
    from argus.store.repo import Repository

    repo = Repository(db.sessions)
    a, b = await seed_two(repo)
    async with repo._s() as s:
        rows = list((await s.execute(select(ClaimRow))).scalars().all())
    for r in rows:
        print(f"{r.claim_id[:4]} geo={r.geohash!r} status={r.status} lat={r.lat} lon={r.lon}")
    print("a.location:", a.location)
    print("b.location:", b.location)
    hits = await repo.claims_in_window(
        a.location.geohash, __import__("datetime").timedelta(hours=1), ["verified", "pending"]
    )
    print("hits:", [h.claim_id[:4] for h in hits])
    await db.close()


asyncio.run(main())
