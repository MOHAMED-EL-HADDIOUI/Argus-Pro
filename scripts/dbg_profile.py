"""Profile the direct-path pipeline to find the per-event bottleneck."""

import asyncio
import cProfile
import io
import pstats
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from argus.config import Settings  # noqa: E402


async def main() -> None:
    from argus.ingestion.connectors.synthetic import SyntheticConnector
    from argus.pipeline import Pipeline

    tmp = Path(tempfile.mkdtemp(prefix="argus-prof-"))
    settings = Settings()
    settings.store.url = f"sqlite+aiosqlite:///{(tmp / 'prof.db').as_posix()}"
    settings.lake.url = str(tmp / "lake")

    pipeline = Pipeline(settings)
    await pipeline.setup()
    synth = SyntheticConnector(settings, pipeline.bus, pipeline.lake)
    batch = synth.make_batch(40)

    profiler = cProfile.Profile()
    profiler.enable()
    for ev in sorted(batch, key=lambda e: e.occurred_at):
        await pipeline._process_counted(ev)
    profiler.disable()

    await pipeline.close()

    buf = io.StringIO()
    stats = pstats.Stats(profiler, stream=buf)
    stats.sort_stats("cumulative").print_stats(22)
    print(buf.getvalue())


asyncio.run(main())
