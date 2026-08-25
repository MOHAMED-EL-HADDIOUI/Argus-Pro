import { useCallback, useEffect, useMemo, useState } from "react";
import { api, openClaimSocket } from "./api";
import {
  STATUS_COLOR,
  TYPE_ICON,
  type Claim,
  type ClaimStatus,
  type ClaimType,
  type ConnState,
  type Health,
  type Tab,
  type TrustScore,
} from "./types";
import MapView from "./components/MapView";
import Feed from "./components/Feed";
import Timeline from "./components/Timeline";
import ClaimDrawer from "./components/ClaimDrawer";
import AgentsTab from "./components/AgentsTab";

const STATUSES: Array<"all" | ClaimStatus> = ["all", "verified", "pending", "escalated", "rejected"];
const TYPES: Array<"all" | ClaimType> = ["all", "earthquake", "flood", "fire", "storm", "other"];
const TABS: Array<{ id: Tab; label: string }> = [
  { id: "feed", label: "Live feed" },
  { id: "queue", label: "Review queue" },
  { id: "agents", label: "Agent trust" },
];

function mergeSnapshot(prev: Map<string, Claim>, incoming: Claim[]): Map<string, Claim> {
  void prev;
  return new Map(incoming.map((c) => [c.claim_id, c]));
}

function mergeUpdate(prev: Map<string, Claim>, c: Claim): Map<string, Claim> {
  const next = new Map(prev);
  next.set(c.claim_id, c);
  return next;
}

function byRecency(a: Claim, b: Claim): number {
  return Date.parse(b.last_updated) - Date.parse(a.last_updated);
}

export default function App() {
  const [claims, setClaims] = useState<Map<string, Claim>>(new Map());
  const [conn, setConn] = useState<ConnState>("offline");
  const [health, setHealth] = useState<Health | null>(null);
  const [trust, setTrust] = useState<TrustScore[]>([]);
  const [tab, setTab] = useState<Tab>("feed");
  const [statusFilter, setStatusFilter] = useState<"all" | ClaimStatus>("all");
  const [typeFilter, setTypeFilter] = useState<"all" | ClaimType>("all");
  const [selectedId, setSelectedId] = useState<string | null>(null);

  useEffect(
    () =>
      openClaimSocket({
        snapshot: (cs) => setClaims((prev) => mergeSnapshot(prev, cs)),
        update: (c) => setClaims((prev) => mergeUpdate(prev, c)),
        state: setConn,
      }),
    [],
  );

  // Health + trust refresh on an interval (cheap reads).
  useEffect(() => {
    let alive = true;
    const tick = async (): Promise<void> => {
      try {
        const [h, t] = await Promise.all([api.health(), api.trust()]);
        if (!alive) return;
        setHealth(h);
        setTrust(t.trust_scores);
      } catch {
        if (alive) setHealth(null);
      }
    };
    void tick();
    const id = window.setInterval(tick, 30_000);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, []);

  const all = useMemo(() => [...claims.values()].sort(byRecency), [claims]);
  const filtered = useMemo(
    () =>
      all.filter(
        (c) =>
          (statusFilter === "all" || c.status === statusFilter) &&
          (typeFilter === "all" || c.claim_type === typeFilter),
      ),
    [all, statusFilter, typeFilter],
  );
  const queue = useMemo(() => all.filter((c) => c.status === "escalated"), [all]);

  const counts = useMemo(() => {
    const acc: Record<ClaimStatus, number> = { pending: 0, verified: 0, rejected: 0, escalated: 0 };
    for (const c of all) acc[c.status] += 1;
    return acc;
  }, [all]);

  const act = useCallback((id: string, decision: "confirm" | "reject") => {
    setClaims((prev) => {
      const cur = prev.get(id);
      if (!cur) return prev;
      const next = new Map(prev);
      next.set(id, { ...cur, status: decision === "confirm" ? "verified" : "rejected" });
      return next;
    });
  }, []);

  const connClass = conn === "live" ? " live" : conn === "polling" ? " polling" : "";

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">◉</span>
          <span className="brand-name">ARGUS</span>
          <span className="brand-sub">multi-agent crisis intelligence</span>
        </div>
        <div className="stats">
          {(Object.keys(counts) as ClaimStatus[]).map((s) => (
            <span key={s} className="stat">
              <span className="dot" style={{ background: STATUS_COLOR[s] }} />
              {counts[s]} <em>{s}</em>
            </span>
          ))}
          <span className={`conn${connClass}`}>
            {conn === "live" ? "● live" : conn === "polling" ? "◐ polling" : "○ offline"}
          </span>
          {health && (
            <span className="stat agents-count" title={health.agents.join(", ")}>
              ⚙ {health.agents.length} agents · {health.connectors} feeds
            </span>
          )}
        </div>
      </header>

      <main className="main">
        <section className="map-wrap">
          <MapView claims={filtered} selectedId={selectedId} onSelect={setSelectedId} />
        </section>

        <aside className="sidebar">
          <div className="filters">
            <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value as typeof statusFilter)}>
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s === "all" ? "all statuses" : s}
                </option>
              ))}
            </select>
            <select value={typeFilter} onChange={(e) => setTypeFilter(e.target.value as typeof typeFilter)}>
              {TYPES.map((t) => (
                <option key={t} value={t}>
                  {t === "all" ? "all types" : `${TYPE_ICON[t]} ${t}`}
                </option>
              ))}
            </select>
          </div>

          <nav className="tabs">
            {TABS.map((t) => (
              <button
                type="button"
                key={t.id}
                className={`tab${tab === t.id ? " active" : ""}`}
                onClick={() => setTab(t.id)}
              >
                {t.label}
                {t.id === "queue" && queue.length > 0 && <span className="badge">{queue.length}</span>}
              </button>
            ))}
          </nav>

          <div className="tab-body">
            {tab === "feed" && (
              <Feed claims={filtered} selectedId={selectedId} onSelect={setSelectedId} />
            )}
            {tab === "queue" && (
              <Feed claims={queue} selectedId={selectedId} onSelect={setSelectedId} />
            )}
            {tab === "agents" && <AgentsTab trust={trust} />}
          </div>

          <Timeline claims={all} />
        </aside>

        {selectedId && (
          <ClaimDrawer claimId={selectedId} onClose={() => setSelectedId(null)} onActed={act} />
        )}
      </main>
    </div>
  );
}
