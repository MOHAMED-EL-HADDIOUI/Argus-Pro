import type { TrustScore } from "../types";
import Sparkline from "./Sparkline";

interface Props {
  trust: TrustScore[];
  /** Trust weights seen this session per `${agent_id}:${claim_type}`, oldest → newest. */
  history?: Record<string, number[]>;
}

/** Adaptive trust weights — the transparency surface for the verification mesh. */
export default function AgentsTab({ trust, history = {} }: Props) {
  const rows = [...trust].sort((a, b) => b.weight - a.weight);
  if (rows.length === 0) {
    return (
      <div className="feed-empty">
        no trust updates yet — scores appear once claims are verified or rejected
      </div>
    );
  }
  return (
    <div className="agents">
      {rows.map((r) => (
        <div key={`${r.agent_id}:${r.claim_type}`} className="agent-row">
          <div className="agent-id">{r.agent_id}</div>
          <div className="agent-type">{r.claim_type}</div>
          <Sparkline values={history[`${r.agent_id}:${r.claim_type}`] ?? []} />
          <div
            className="weight-bar"
            title="Trust weight — red: low (< 0.35), green: high (> 0.7)"
          >
            <div
              className="weight-fill"
              style={{ width: `${Math.min(100, r.weight * 100)}%` }}
              data-low={r.weight < 0.35 || undefined}
              data-high={r.weight > 0.7 || undefined}
            />
          </div>
          <span className="weight-num">{r.weight.toFixed(2)}</span>
          <span className="agent-updates" title="EMA updates">
            n={r.updates}
          </span>
        </div>
      ))}
    </div>
  );
}
