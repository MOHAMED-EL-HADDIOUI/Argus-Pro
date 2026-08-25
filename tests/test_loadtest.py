"""Load test harness: fast end-to-end run, report persistence, percentile math."""

from __future__ import annotations

from argus.loadtest import LoadTestReport, _pct, run_loadtest, save_report


async def test_run_loadtest_end_to_end(settings):
    report = await run_loadtest(settings, rate=2000.0, duration=0.2, batch_size=40)
    assert report.events_sent > 0
    assert report.events_processed == report.events_sent  # direct path, nothing dropped
    assert report.errors == 0
    assert report.throughput_eps > 0
    assert report.latency_p50_ms >= 0 and report.latency_p99_ms >= report.latency_p50_ms
    assert "py" in report.meta["platform"]
    assert report.claims_created >= 0


async def test_report_markdown_and_save(settings, tmp_path):
    report = await run_loadtest(settings, rate=1500.0, duration=0.1)
    md = report.markdown()
    assert "**Measured throughput**" in md and "ARGUS load-test report" in md
    out = save_report(report, tmp_path / "out")
    assert out.name == "loadtest_report.md" and out.exists()
    assert (tmp_path / "out" / "loadtest_report.json").exists()


def test_pct_bounds():
    assert _pct([3.5], 50) == 3.5
    assert _pct([float(i) for i in range(1, 101)], 95) == 96.0
    assert _pct([1.0, 2.0], 99) == 2.0  # clamps to last element


def test_zero_wall_seconds_is_survivable():
    report = LoadTestReport(rate_eps=10, duration_s=0)
    assert report.throughput_eps == 0.0
