import { useMemo } from "react";
import type { Claim } from "../types";

const HOUR_MS = 3_600_000;

/** Claims-per-hour bar chart over the trailing 24 h window. */
export default function Timeline({ claims }: { claims: Claim[] }) {
  const buckets = useMemo(() => {
    const now = Date.now();
    const start = now - 23 * HOUR_MS;
    const out = Array.from({ length: 24 }, (_, i) => ({
      t: start + i * HOUR_MS,
      n: 0,
      verified: 0,
    }));
    for (const c of claims) {
      const t = Date.parse(c.first_seen);
      if (Number.isNaN(t)) continue;
      const idx = Math.floor((t - start) / HOUR_MS);
      if (idx >= 0 && idx < 24) {
        out[idx].n += 1;
        if (c.status === "verified") out[idx].verified += 1;
      }
    }
    return out;
  }, [claims]);

  const max = Math.max(1, ...buckets.map((b) => b.n));

  return (
    <div className="timeline">
      <div className="timeline-title">claims / hour · last 24h</div>
      <div className="timeline-bars">
        {buckets.map((b, i) => (
          <div key={i} className="timeline-col" title={`${b.n} claim(s), ${b.verified} verified`}>
            <div className="timeline-stack">
              <div
                className="timeline-bar"
                style={{ height: `${(b.n / max) * 100}%` }}
                data-empty={b.n === 0 || undefined}
              >
                {b.verified > 0 && (
                  <div
                    className="timeline-verified"
                    style={{ height: `${(b.verified / Math.max(b.n, 1)) * 100}%` }}
                  />
                )}
              </div>
            </div>
            <div className="timeline-label">{new Date(b.t).getHours()}</div>
          </div>
        ))}
      </div>
    </div>
  );
}
