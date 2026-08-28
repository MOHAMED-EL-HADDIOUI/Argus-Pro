import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import {
  STATUS_COLOR,
  TYPE_ICON,
  type CriticFlag,
  type Evidence,
  type EvidenceObservation,
  type EvidenceTrace,
  type HumanReview,
} from "../types";

function pct(x: number): string {
  return `${(x * 100).toFixed(0)}%`;
}

function fmtTs(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString();
}

/** Public proof trail for one claim — renders GET /claims/{id}/evidence. */
export default function EvidencePage() {
  const { claimId = "" } = useParams();
  const [evidence, setEvidence] = useState<Evidence | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    setEvidence(null);
    setError(null);
    api
      .evidence(claimId)
      .then((e) => alive && setEvidence(e))
      .catch((e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [claimId]);

  if (error !== null && error.includes(": 404")) {
    return (
      <div className="evidence-page evidence-missing">
        <Link className="ev-back" to="/">
          ← back to dashboard
        </Link>
        <h1>claim not found</h1>
        <p>
          no claim with id <code>{claimId}</code> — it may never have formed or has since been
          dropped.
        </p>
      </div>
    );
  }
  if (error !== null) {
    return (
      <div className="evidence-page evidence-missing">
        <Link className="ev-back" to="/">
          ← back to dashboard
        </Link>
        <h1>evidence unavailable</h1>
        <p>{error}</p>
      </div>
    );
  }
  if (!evidence) {
    return (
      <div className="evidence-page">
        <div className="drawer-loading">loading evidence trail…</div>
      </div>
    );
  }

  return (
    <div className="evidence-page">
      <Link className="ev-back" to="/">
        ← back to dashboard
      </Link>

      <header className="ev-head">
        <span className="ev-icon" aria-hidden="true">
          {TYPE_ICON[evidence.claim_type] ?? "❓"}
        </span>
        <div className="ev-head-main">
          <h1 className="ev-title">
            {evidence.claim_type} · <code>{evidence.claim_id}</code>
          </h1>
          <p className="ev-summary">{evidence.summary}</p>
        </div>
        <span
          className="status-chip"
          style={{ borderColor: STATUS_COLOR[evidence.status] ?? "#94a3b8" }}
        >
          {evidence.status}
        </span>
      </header>

      <section className="ev-section">
        <h2>verification score</h2>
        <div className="score-row">
          <span>consensus (noisy-OR over trust·confidence)</span>
          <strong>{pct(evidence.verification_score)}</strong>
        </div>
        <div className="score-row">
          <span>after critic penalties</span>
          <strong>{pct(evidence.penalized_score)}</strong>
        </div>
        <div className="score-row">
          <span>effective (human review applied)</span>
          <strong>{pct(evidence.effective_score)}</strong>
        </div>
        <div
          className="score-bar"
          role="img"
          aria-label={`effective score ${pct(evidence.effective_score)}`}
        >
          <div
            className="score-fill"
            style={{ width: `${Math.min(100, evidence.effective_score * 100)}%` }}
          />
          <span className="score-tick" style={{ left: "55%" }} title="escalate threshold 0.55" />
          <span className="score-tick" style={{ left: "70%" }} title="verify threshold 0.70" />
        </div>
        <p className="section-hint">
          verified ≥ 70% with ≥ 2 independent modalities · 55–70% escalates to human review
        </p>
      </section>

      <section className="ev-section">
        <h2>modalities</h2>
        <div className="ev-mods">
          {evidence.modalities.length > 0 ? (
            evidence.modalities.map((m) => (
              <span key={m} className={`mod mod-${m}`}>
                {m}
              </span>
            ))
          ) : (
            <span className="section-hint">none recorded</span>
          )}
        </div>
      </section>

      <section className="ev-section">
        <h2>observations ({evidence.observations.length})</h2>
        {evidence.observations.length === 0 ? (
          <p className="section-hint">no observations attached</p>
        ) : (
          evidence.observations.map((o, i) => (
            <ObservationRow key={o.observation_id ?? i} obs={o} />
          ))
        )}
      </section>

      {evidence.critic_flags.length > 0 && (
        <section className="ev-section">
          <h2>critic flags ({evidence.critic_flags.length})</h2>
          {evidence.critic_flags.map((f, i) => (
            <FlagRow key={i} flag={f} />
          ))}
          <p className="section-hint">each contradiction multiplies the consensus score</p>
        </section>
      )}

      <section className="ev-section">
        <h2>timeline ({evidence.timeline.length})</h2>
        {evidence.timeline.length === 0 ? (
          <p className="section-hint">no trace spans recorded</p>
        ) : (
          <div className="trace-list">
            {[...evidence.timeline]
              .sort((a, b) => a.ts.localeCompare(b.ts))
              .map((t, i) => (
                <TraceRow key={i} trace={t} />
              ))}
          </div>
        )}
      </section>

      {evidence.human_review && (
        <section className="ev-section">
          <h2>human review</h2>
          <ReviewBox review={evidence.human_review} />
        </section>
      )}

      <section className="ev-section">
        <h2>alerts</h2>
        {evidence.alerts_sent.length === 0 ? (
          <p className="section-hint">no alerts dispatched</p>
        ) : (
          <ul className="ev-alerts">
            {evidence.alerts_sent.map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ul>
        )}
      </section>

      <footer className="ev-foot">
        verified {fmtTs(evidence.verified_at)} · consensus formula: 1 − Π(1 − trust·confidence) over
        independent observations — every number above is server-computed and auditable via{" "}
        <code>GET /claims/{evidence.claim_id}/evidence</code>
      </footer>
    </div>
  );
}

function ObservationRow({ obs }: { obs: EvidenceObservation }) {
  return (
    <div className="obs-row ev-obs">
      <div className="obs-head">
        <span className={`mod mod-${obs.modality}`}>{obs.modality}</span>
        <span className="obs-agent">{obs.agent_id}</span>
        <span className="obs-conf">c={obs.confidence?.toFixed?.(2) ?? obs.confidence}</span>
        <span className="obs-conf" title="EMA trust weight at review time">
          w={obs.trust_weight.toFixed(2)}
        </span>
      </div>
      <div className="contrib-bar" title={`contribution = trust × confidence`}>
        <div
          className="contrib-fill"
          style={{ width: `${Math.min(100, obs.contribution * 100)}%` }}
        />
      </div>
      <div className="obs-summary">
        {obs.summary}
        <span className="obs-contrib">contribution {obs.contribution.toFixed(3)}</span>
      </div>
    </div>
  );
}

function FlagRow({ flag }: { flag: CriticFlag }) {
  return (
    <div className="flag-row">
      <span className="flag-kind">{String(flag.kind ?? "flag")}</span>
      <span>{String(flag.detail ?? "")}</span>
      {typeof flag.penalty === "number" && (
        <span className="flag-penalty">×{flag.penalty.toFixed(2)}</span>
      )}
    </div>
  );
}

function TraceRow({ trace }: { trace: EvidenceTrace }) {
  const detailText =
    trace.detail == null
      ? ""
      : typeof trace.detail === "string"
        ? trace.detail
        : (() => {
            try {
              const d = trace.detail as unknown as Record<string, unknown>;
              if (d && typeof d === "object") {
                if ("summary" in d) return String(d.summary ?? JSON.stringify(d));
                if ("reason" in d) {
                  const flags = Array.isArray(d.flags) ? (d.flags as string[]).join(",") : "";
                  return `${String(d.reason ?? "")}${flags ? ` · flags: ${flags}` : ""} · score ${d.score ?? "?"}${d.penalized != null ? `→${d.penalized}` : ""}`;
                }
              }
              return JSON.stringify(d, null, 2);
            } catch {
              return String(trace.detail);
            }
          })();
  return (
    <div className="trace-row">
      <div className="trace-dot" data-stage={trace.stage} />
      <div>
        <div className="trace-line">
          <code>{trace.stage}</code>
          <span className="trace-agent">{trace.agent_id}</span>
          <time>{new Date(trace.ts).toLocaleTimeString()}</time>
        </div>
        <div className="trace-detail">{detailText}</div>
      </div>
    </div>
  );
}

function ReviewBox({ review }: { review: HumanReview }) {
  return (
    <div className="review-box">
      <strong>{review.reviewer}</strong> — {review.decision}
      {review.note ? ` · ${review.note}` : ""}
    </div>
  );
}
