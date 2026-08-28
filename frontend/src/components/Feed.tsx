import { STATUS_COLOR, TYPE_ICON, type Claim } from "../types";

interface Props {
  claims: Claim[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  /** False when the mesh has produced no claims at all (vs. filters hiding them). */
  hasAnyClaims?: boolean;
}

export function ago(iso: string): string {
  const s = Math.max(0, (Date.now() - Date.parse(iso)) / 1000);
  if (s < 60) return `${Math.floor(s)}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  if (s < 86400) return `${Math.floor(s / 3600)}h`;
  return `${Math.floor(s / 86400)}d`;
}

/** Reverse-chronological claim feed rows. */
export default function Feed({ claims, selectedId, onSelect, hasAnyClaims = true }: Props) {
  if (claims.length === 0) {
    return (
      <div className="feed-empty">
        {hasAnyClaims
          ? "no claims match the current filters"
          : "no claims yet — waiting for the first signals from the ingestion mesh"}
      </div>
    );
  }
  return (
    <div className="feed">
      {claims.map((c) => (
        <button
          type="button"
          key={c.claim_id}
          className={`feed-row${c.claim_id === selectedId ? " selected" : ""}`}
          onClick={() => onSelect(c.claim_id)}
        >
          <span className="feed-icon" aria-hidden="true">
            {TYPE_ICON[c.claim_type] ?? "❓"}
          </span>
          <span className="feed-main">
            <span className="feed-summary">{c.summary || c.claim_type}</span>
            <span className="feed-meta">
              <span
                className="dot"
                aria-hidden="true"
                style={{ background: STATUS_COLOR[c.status] ?? "#94a3b8" }}
              />
              {c.status} · {c.modalities.join("+") || "?"} · {c.n_observations} obs ·{" "}
              {c.geohash}
            </span>
          </span>
          <span className="feed-right">
            <span className="feed-score">{(c.verification_score * 100).toFixed(0)}%</span>
            <span className="feed-time">{ago(c.last_updated)}</span>
          </span>
        </button>
      ))}
    </div>
  );
}
