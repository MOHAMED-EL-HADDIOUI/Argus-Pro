"""Raw-event archive: partitioned Parquet (topic / yyyy / mm / dd / hh).

Local directory by default; ``s3://bucket/prefix`` (MinIO/S3) when configured.
The archive is what makes backtests reproducible: replay from here, never
from live APIs (see docs/evaluation.md).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from argus.config import Settings

logger = logging.getLogger(__name__)


class ParquetLake:
    def __init__(self, settings: Settings) -> None:
        self.url = settings.lake.url
        self._fs = None
        self._root = self.url
        if self.url.startswith("s3://"):
            import pyarrow.fs as pafs  # requires the `s3` extra at runtime

            self._fs, path = pafs.S3FileSystem.from_uri(self.url)
            self._root = path
        else:
            Path(self.url).mkdir(parents=True, exist_ok=True)

    def write(self, topic: str, records: list[dict[str, Any]]) -> str:
        """Append records to this hour's partition; returns an s3-style ref."""
        if not records:
            return ""
        import pyarrow as pa
        import pyarrow.parquet as pq

        now = datetime.now(UTC)
        rel = f"{topic}/year={now:%Y}/month={now:%m}/day={now:%d}/{now:%H}.parquet"
        table = pa.Table.from_pylist(records)
        if self._fs is not None:
            full = f"{self._root}/{rel}"
            # pyarrow has no native append; read-modify-write is fine at this scale.
            try:
                existing = pq.read_table(full, filesystem=self._fs)
            except Exception:
                existing = None
            if existing is not None:
                table = pa.concat_tables([existing, table])
            pq.write_table(table, full, filesystem=self._fs)
            return f"s3://{self.url.split('://', 1)[1]}/{rel}"
        full = Path(self._root) / rel
        full.parent.mkdir(parents=True, exist_ok=True)
        if full.exists():
            existing = pq.read_table(full)
            table = pa.concat_tables([existing, table])
        pq.write_table(table, full)
        return f"lake://{rel}"

    def read_topic_day(self, topic: str, day: str) -> list[dict[str, Any]]:
        """Read all records for a topic on ``day`` (yyyy-mm-dd) — replay path."""
        import pyarrow.parquet as pq

        y, m, d = day.split("-")
        pattern = Path(self._root) / topic / f"year={y}" / f"month={m}" / f"day={d}"
        records: list[dict[str, Any]] = []
        if self._fs is not None:
            import pyarrow.fs as pafs

            sel = pafs.FileSelector(
                f"{self._root}/{topic}/year={y}/month={m}/day={d}", recursive=True
            )
            for f in self._fs.get_file_info(sel):
                records.extend(pq.read_table(f.path, filesystem=self._fs).to_pylist())
            return records
        if not pattern.exists():
            return []
        for f in sorted(pattern.glob("*.parquet")):
            records.extend(pq.read_table(f).to_pylist())
        return records
