import { useEffect, useState } from "react";
import { api } from "../api";
import {
  STATUS_COLOR,
  TYPE_ICON,
  type ClaimDetail,
  type Observation,
  type TraceSpan,
} from "../types";

interface Props {
  claimId: string;
  onClose: () => void;
  onActed: (id: string, decision: "confirm" | "reject") => void;
}

function ago(iso: string | null): string {
  if (!iso) return "—";
  const s = Math.max(0, (Date.now() - Date.parse(iso)) / 1000);
  if (s < 60) return `${Math.floor(s)}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

/** Right-side drawer with the full public evidence trail for one claim. */
export default function ClaimDrawer({ claimId, onClose, onActed }: Props) {
  const [detail, setDetail] = useState<ClaimDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    setDetail(null);
    setError(null);
    api
      .claim(claimId)
      .then((d) => alive && setDetail(d))
      .catch((e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [claimId]);

  const act = async (decision: "confirm" | "reject"): Promise<void> => {
    if (!detail || busy) return;
    setBusy(true);
    try {
      await api.review(detail.claim_id, decision);
      onActed(detail.claim_id, decision);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="drawer">
      <div className="drawer-head">
        <span className="drawer-icon">{detail ? TYPE_ICON[detail.claim_type] : "…"}</span>
        <div className="drawer-title">
          <div className="drawer-name">
            {detail ? `${detail.claim_type} · ${detail.geohash}` : claimId}
          </div>
          {detail && (
            <div className="drawer-sub">
              <span className="status-chip" style={{ borderColor: STATUS_COLOR[detail.status] }}>
                {detail.status}
              </span>
              <span>score {(detail.verification_score * 100).toFixed(0)}%</span>
              <span>{ago(detail.last_updated)}</span>
            </div>
          )}
        </div>
        <button type="button" className="icon-btn" onClick={onClose} title="Close">
          ✕
        </button>
      </div>

      {error && <div className="drawer-error">{error}</div>}
      {!detail && !error && <div className="drawer-loading">loading evidence trail…</div>}

      {detail && (
        <div className="drawer-body">
          <p className="drawer-summary">{detail.summary}</p>

          <dl className="meta-grid">
            <div>
              <dt>location</dt>
              <dd>
                {detail.lat.toFixed(3)}, {detail.lon.toFixed(3)}
              </dd>
            </div>
            <div>
              <dt>modalities</dt>
              <dd>{detail.modalities.join(" + ") || "—"}</dd>
            </div>
            <div>
              <dt>severity</dt>
              <dd>{detail.severity.toFixed(2)}</dd>
            </div>
            <div>
              <dt>verified</dt>
              <dd>{ago(detail.verified_at)}</dd>
            </div>
            <div>
              <dt>first seen</dt>
              <dd>{ago(detail.first_seen)}</dd>
            </div>
            <div>
              <dt>alerts</dt>
              <dd>{detail.alerts_sent.length}</dd>
            </div>
          </dl>

          {detail.critic_flags.length > 0 && (
            <Section title={`critic flags (${detail.critic_flags.length})`}>
              {detail.critic_flags.map((f, i) => (
                <div key={i} className="flag-row">
                  <span className="flag-kind">{String(f.kind ?? "flag")}</span>
                  <span>{String(f.detail ?? "")}</span>
                  {typeof f.penalty === "number" && (
                    <span className="flag-penalty">×{f.penalty.toFixed(2)}</span>
                  )}
                </div>
              ))}
            </Section>
          )}

          {detail.plan.length > 0 && (
            <Section title={`response plan (${detail.plan.length})`}>
              {detail.plan.map((p, i) => (
                <div key={i} className="plan-row">
                  <strong>{String(p.action ?? p.asset ?? `step ${i + 1}`)}</strong>
                  {typeof p.priority === "number" && (
                    <span className="plan-priority">P{p.priority.toFixed(2)}</span>
                  )}
                  {typeof p.rationale === "string" && <em>{p.rationale}</em>}
                </div>
              ))}
            </Section>
          )}

          {detail.simulation && (
            <Section title="spread simulation">
              <pre className="mono-block">{JSON.stringify(detail.simulation, null, 2)}</pre>
            </Section>
          )}

          <Section title={`supporting observations (${detail.observations.length})`}>
            {detail.observations.map((o, i) => (
              <ObservationRow key={o.observation_id ?? i} obs={o} />
            ))}
          </Section>

          <Section title={`evidence trail (${detail.traces.length})`}>
            <div className="trace-list">
              {[...detail.traces]
                .sort((a, b) => a.ts.localeCompare(b.ts))
                .map((t, i) => (
                  <TraceRow key={i} trace={t} />
                ))}
            </div>
          </Section>

          {detail.human_review && (
            <Section title="human review">
              <div className="review-box">
                <strong>{detail.human_review.reviewer}</strong> — {detail.human_review.decision}
                {detail.human_review.note ? ` · ${detail.human_review.note}` : ""}
              </div>
            </Section>
          )}

          {detail.status === "escalated" && (
            <div className="drawer-actions">
              <button type="button" className="btn confirm" disabled={busy} onClick={() => act("confirm")}>
                ✓ Confirm
              </button>
              <button type="button" className="btn reject" disabled={busy} onClick={() => act("reject")}>
                ✕ Reject
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="drawer-section">
      <h3>{title}</h3>
      {children}
    </section>
  );
}

function ObservationRow({ obs }: { obs: Observation }) {
  return (
    <div className="obs-row">
      <div className="obs-head">
        <span className={`mod mod-${obs.modality}`}>{obs.modality}</span>
        <span className="obs-agent">{obs.agent_id}</span>
        <span className="obs-conf">c={obs.confidence?.toFixed?.(2) ?? obs.confidence}</span>
      </div>
      <div className="obs-summary">{obs.summary}</div>
    </div>
  );
}

function TraceRow({ trace }: { trace: TraceSpan }) {
  return (
    <div className="trace-row">
      <div className="trace-dot" data-stage={trace.stage} />
      <div>
        <div className="trace-line">
          <code>{trace.stage}</code>
          <span className="trace-agent">{trace.agent_id}</span>
          <time>{new Date(trace.ts).toLocaleTimeString()}</time>
        </div>
        <div className="trace-detail">{trace.detail}</div>
      </div>
    </div>
  );
}
