import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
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

/** Selector for elements that may take a Tab stop inside the dialog. */
const FOCUSABLE =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** Right-side modal drawer with the full public evidence trail for one claim. */
export default function ClaimDrawer({ claimId, onClose, onActed }: Props) {
  const [detail, setDetail] = useState<ClaimDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [reviewer, setReviewer] = useState("");
  const [note, setNote] = useState("");
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const closeBtnRef = useRef<HTMLButtonElement | null>(null);

  // Modal semantics: focus moves into the dialog on open and returns to the
  // invoking element (the feed row) when it closes.
  useEffect(() => {
    const previous =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    closeBtnRef.current?.focus();
    return () => previous?.focus();
  }, []);

  // Escape closes; Tab is trapped inside the dialog.
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent): void => {
      if (e.key === "Escape") {
        onClose();
        return;
      }
      if (e.key !== "Tab") return;
      const root = dialogRef.current;
      if (!root) return;
      const focusables = Array.from(root.querySelectorAll<HTMLElement>(FOCUSABLE));
      if (focusables.length === 0) {
        e.preventDefault();
        return;
      }
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      const active = document.activeElement;
      if (!(active instanceof Node) || !root.contains(active)) {
        e.preventDefault();
        first.focus();
      } else if (e.shiftKey && active === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && active === last) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown, true);
    return () => document.removeEventListener("keydown", onKeyDown, true);
  }, [onClose]);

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
      await api.review(detail.claim_id, decision, note, reviewer.trim() || "ops");
      onActed(detail.claim_id, decision);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      ref={dialogRef}
      className="drawer"
      role="dialog"
      aria-modal="true"
      aria-labelledby="claim-drawer-title"
    >
      <div className="drawer-head">
        <span className="drawer-icon" aria-hidden="true">
          {detail ? (TYPE_ICON[detail.claim_type] ?? "❓") : "…"}
        </span>
        <div className="drawer-title">
          <h2 className="drawer-name" id="claim-drawer-title">
            {detail ? `${detail.claim_type} · ${detail.geohash}` : claimId}
          </h2>
          {detail && (
            <div className="drawer-sub">
              <span
                className="status-chip"
                style={{ borderColor: STATUS_COLOR[detail.status] ?? "#94a3b8" }}
              >
                {detail.status}
              </span>
              <span>score {(detail.verification_score * 100).toFixed(0)}%</span>
              <span>{ago(detail.last_updated)}</span>
              <Link className="ev-link" to={`/claims/${detail.claim_id}`}>
                full evidence trail ↗
              </Link>
            </div>
          )}
        </div>
        <button
          ref={closeBtnRef}
          type="button"
          className="icon-btn"
          onClick={onClose}
          aria-label="Close details"
          title="Close details"
        >
          ✕
        </button>
      </div>

      {error && <div className="drawer-error" role="alert">{error}</div>}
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

          <p className="drawer-hint">Verified ≥70% with ≥2 independent modalities</p>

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
              <p className="section-hint">Each contradiction multiplies the score by 0.85</p>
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
            <>
              <div className="drawer-actions">
                <button
                  type="button"
                  className="btn confirm"
                  disabled={busy}
                  onClick={() => act("confirm")}
                >
                  ✓ Confirm
                </button>
                <button
                  type="button"
                  className="btn reject"
                  disabled={busy}
                  onClick={() => act("reject")}
                >
                  ✕ Reject
                </button>
              </div>
              <div className="review-form">
                <input
                  value={reviewer}
                  placeholder="your name"
                  aria-label="Reviewer name"
                  maxLength={120}
                  onChange={(e) => setReviewer(e.target.value)}
                />
                <textarea
                  value={note}
                  aria-label="Review note"
                  maxLength={2000}
                  rows={3}
                  placeholder="optional note for the audit trail"
                  onChange={(e) => setNote(e.target.value)}
                />
              </div>
            </>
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
  const detailText =
    trace.detail == null
      ? ""
      : typeof trace.detail === "string"
        ? trace.detail
        : (() => {
            try {
              // Backend stores detail as a JSON object (e.g. {summary, confidence, modality}
              // or {score, penalized, modalities, status, reason, flags}) — stringify for display.
              const d = trace.detail as unknown;
              if (d && typeof d === "object") {
                // Prefer a short human line when the object has a known shape
                if ("summary" in (d as Record<string, unknown>)) return String((d as Record<string, unknown>).summary ?? JSON.stringify(d));
                if ("reason" in (d as Record<string, unknown>)) {
                  const r = d as Record<string, unknown>;
                  const flags = Array.isArray(r.flags) ? (r.flags as string[]).join(",") : "";
                  return `${String(r.reason ?? "")}${flags ? ` · flags: ${flags}` : ""} · score ${r.score ?? "?"}${r.penalized != null ? `→${r.penalized}` : ""}`;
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
