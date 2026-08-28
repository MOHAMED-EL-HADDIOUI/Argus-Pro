"""Debug: replay the Al Haouz dataset and dump every claim with its evidence."""

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from argus.config import Settings  # noqa: E402
from argus.replay import run_replay  # noqa: E402
from argus.store.db import Database  # noqa: E402
from argus.store.repo import Repository  # noqa: E402


async def main() -> None:
    import tempfile

    tmp = Path(tempfile.mkdtemp(prefix="argus-dbg-"))
    settings = Settings()
    settings.store.url = f"sqlite+aiosqlite:///{(tmp / 'dbg.db').as_posix()}"
    settings.lake.url = str(tmp / "lake")

    dataset = ROOT / "eval" / "datasets" / "al_haouz_2023"
    result = await run_replay(dataset, settings)

    db = Database(settings)
    repo = Repository(db.sessions)
    claims = await repo.list_claims(limit=10000)
    from sqlalchemy import select

    from argus.store.models import ObservationRow

    async with db.sessions() as s:
        obs_rows = list((await s.execute(select(ObservationRow))).scalars().all())
    await db.close()

    print(f"\nreplay: {result.events_total} events -> {result.observations} observations")
    for c in sorted(claims, key=lambda c: c.first_seen):
        print(
            f"\nclaim {c.claim_id} [{c.status.value}] type={c.claim_type.value} "
            f"score={c.verification_score:.3f} penalized={c.penalized_score} "
            f"geohash={c.location.geohash} flags={list(c.critic_flags)}"
        )
        print(f"  first_seen={c.first_seen.isoformat()}")
        for o in obs_rows:
            if o.claim_id == c.claim_id:
                print(
                    f"    - {o.agent_id:<22} {o.modality:<9} conf={o.confidence:.2f} {o.summary[:70]!r}"
                )


asyncio.run(main())
