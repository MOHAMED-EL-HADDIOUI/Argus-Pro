"""ARGUS command-line interface.

argus serve        start the API (dashboard backend)
argus run          full live pipeline (connectors + agents + mesh + API)
argus demo         offline synthetic scenario end-to-end, prints claims
argus scenario     run one scripted scenario (earthquake | hoax_flood | lone_signal)
argus scenario-all run all scripted scenarios, writes docs/demo/output.md
argus backtest     replay a dataset and score against ground truth
argus loadtest     measured synthetic throughput benchmark
argus fetch-dataset  build the Al Haouz 2023 dataset from the real USGS archive
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import typer

from argus.config import Settings, get_settings
from argus.observability.logging import configure_logging

app = typer.Typer(help="ARGUS — multi-agent crisis intelligence platform", no_args_is_help=True)
DEFAULT_DATASET = Path("eval/datasets/al_haouz_2023")


def _settings() -> Settings:
    return get_settings()


def _setup_logging(settings: Settings) -> None:
    configure_logging(settings.log_level)


@app.command()
def serve(host: str | None = None, port: int | None = None) -> None:
    """Run the FastAPI service (dashboard backend)."""
    import uvicorn

    settings = _settings()
    _setup_logging(settings)
    uvicorn.run(
        "argus.api.main:create_app",
        factory=True,
        host=host or settings.api.host,
        port=port or settings.api.port,
        log_level=settings.log_level.lower(),
    )


@app.command()
def run() -> None:
    """Run the full live pipeline (ingestion + agents + mesh + maintenance)."""
    settings = _settings()
    _setup_logging(settings)

    async def _main() -> None:
        from argus.pipeline import Pipeline

        pipeline = Pipeline(settings)
        await pipeline.run_live()

    try:
        asyncio.run(_main())
    except KeyboardInterrupt:
        typer.echo("stopped")


@app.command()
def demo(events: int = 24) -> None:
    """Offline synthetic scenario through the whole pipeline, prints results."""
    settings = _settings()
    _setup_logging(settings)

    async def _main() -> None:
        from argus.ingestion.connectors.synthetic import SyntheticConnector
        from argus.pipeline import Pipeline

        pipeline = Pipeline(settings)
        await pipeline.setup()
        synth = SyntheticConnector(settings, pipeline.bus, pipeline.lake)
        batch = synth.make_batch(events)
        obs = 0
        for ev in sorted(batch, key=lambda e: e.occurred_at):
            obs += await pipeline._process_counted(ev)

        claims = await pipeline.repo.list_claims(limit=100)
        verified = [c for c in claims if c.status.value == "verified"]
        escalated = [c for c in claims if c.status.value == "escalated"]
        typer.echo(
            f"\nprocessed {events} synthetic events -> {obs} observations -> {len(claims)} claims"
        )
        typer.echo(f"  verified:  {len(verified)}")
        typer.echo(f"  escalated: {len(escalated)}")
        typer.echo(f"  pending:   {sum(1 for c in claims if c.status.value == 'pending')}")
        typer.echo(f"  rejected:  {sum(1 for c in claims if c.status.value == 'rejected')}")
        for c in verified[:5]:
            typer.echo(
                f"\n  + {c.claim_id} [{c.claim_type.value}] score={c.effective_score():.2f} "
                f"modalities={sorted(m.value for m in c.modalities)}"
            )
            typer.echo(f"    {c.best_summary[:110]}")
        await pipeline.close()

    asyncio.run(_main())


@app.command()
def scenario(
    name: str = typer.Argument("earthquake", help="earthquake | hoax_flood | lone_signal"),
    seed: int | None = None,
    json_out: bool = False,
) -> None:
    """Run one scripted end-to-end scenario in an isolated store; exit 1 on fail verdict."""
    settings = _settings()
    _setup_logging(settings)

    async def _main() -> int:
        from eval.scenario_runner import SCENARIOS, run_scenario

        if name not in SCENARIOS:
            choices = ", ".join(sorted(SCENARIOS))
            typer.echo(f"unknown scenario '{name}' — choose from: {choices}", err=True)
            return 2
        result = await run_scenario(name, seed=seed, settings=settings)
        if json_out:
            typer.echo(json.dumps(result.to_dict(), indent=2))
        else:
            typer.echo(result.render())
        return 0 if result.verdict == "pass" else 1

    raise typer.Exit(asyncio.run(_main()))


@app.command(name="scenario-all")
def scenario_all(out: Path = Path("docs/demo/output.md")) -> None:
    """Run every scripted scenario and write the verdict report (default docs/demo/output.md)."""
    settings = _settings()
    _setup_logging(settings)

    async def _main() -> int:
        from eval.scenario_runner import SCENARIOS, render_markdown, run_scenario

        results = [await run_scenario(name, settings=settings) for name in sorted(SCENARIOS)]
        for r in results:
            typer.echo(r.render())
        md = render_markdown(results) + "\n" + "\n".join(r.render() for r in results)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md, encoding="utf-8")  # noqa: ASYNC240 - one-shot report write
        typer.echo(f"\nwrote verdict report to {out}")
        return 0 if all(r.verdict == "pass" for r in results) else 1

    raise typer.Exit(asyncio.run(_main()))


@app.command()
def backtest(dataset: Path = DEFAULT_DATASET, json_out: bool = False) -> None:
    """Replay a dataset and evaluate precision/recall vs its ground truth."""
    settings = _settings()
    _setup_logging(settings)

    async def _main() -> int:
        from eval.backtest_runner import BacktestRunner

        runner = BacktestRunner(settings)
        report = await runner.run(dataset)
        if json_out:
            typer.echo(json.dumps(report.to_dict(), indent=2))
        else:
            typer.echo(report.render())
        return 0 if report.gate_passed else 1

    raise typer.Exit(asyncio.run(_main()))


@app.command()
def loadtest(rate: float = 500.0, duration: float = 30.0, out: Path = Path("data")) -> None:
    """Measured synthetic throughput benchmark; writes data/loadtest_report.md."""
    import shutil
    import tempfile

    settings = _settings()
    _setup_logging(settings)

    # Isolated state, same rule as the backtest: a benchmark against a dev
    # database whose claims already carry thousands of observations measures
    # history, not throughput. Fresh store -> reproducible numbers.
    tmp = Path(tempfile.mkdtemp(prefix="argus-loadtest-"))
    settings = settings.model_copy(deep=True)
    settings.store.url = f"sqlite+aiosqlite:///{(tmp / 'load.db').as_posix()}"
    settings.lake.url = str(tmp / "lake")

    async def _main() -> str:
        from argus.loadtest import run_loadtest, save_report

        try:
            report = await run_loadtest(settings, rate=rate, duration=duration)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        path = save_report(report, out)
        typer.echo(report.markdown())
        return str(path)

    asyncio.run(_main())


@app.command()
def init_db() -> None:
    """Create the database schema."""
    settings = _settings()

    async def _main() -> None:
        from argus.store.db import Database

        db = Database(settings)
        await db.init()
        await db.close()
        typer.echo(f"schema ready at {settings.store.url}")

    asyncio.run(_main())


@app.command(name="fetch-dataset")
def fetch_dataset(
    out: Path = DEFAULT_DATASET,
    start: str = "2023-09-08",
    days: int = 3,
    min_magnitude: float = 3.0,
) -> None:
    """Fetch the real USGS catalog for the Al Haouz event into a dataset dir."""

    async def _main() -> None:
        from datetime import datetime, timedelta

        import httpx

        from argus.ingestion.connectors.usgs import fetch_fdsn_history

        end = datetime.fromisoformat(start) + timedelta(days=days)
        async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
            events = await fetch_fdsn_history(
                client,
                datetime.fromisoformat(start),
                end,
                min_magnitude=min_magnitude,
                bbox=(29.0, 33.0, -11.0, -6.0),
            )
        out.mkdir(parents=True, exist_ok=True)  # noqa: ASYNC240 - one-shot fetch write
        with open(out / "raw_events.jsonl", "w", encoding="utf-8") as f:  # noqa: ASYNC230 - one-shot fetch write
            for ev in events:
                f.write(ev.model_dump_json() + "\n")
        typer.echo(f"wrote {len(events)} real USGS events to {out / 'raw_events.jsonl'}")

    asyncio.run(_main())


def main() -> None:
    app()


if __name__ == "__main__":
    main()
