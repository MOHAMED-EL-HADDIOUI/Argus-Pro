import { useCallback, useEffect, useMemo, useState } from "react";
import { api, openClaimSocket } from "./api";
import { byRecency, byUrgency } from "./sort";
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
import ErrorBoundary from "./components/ErrorBoundary";
import Walkthrough from "./components/Walkthrough";

const STATUSES: Array<"all" | ClaimStatus> = ["all", "verified", "pending", "escalated", "rejected"];
const TYPES: Array<"all" | ClaimType> = ["all", "earthquake", "flood", "fire", "storm", "other"];
const TABS: Array<{ id: Tab; label: string }> = [
  { id: "feed", label: "Live feed" },
  { id: "queue", label: "Review queue" },
  { id: "agents", label: "Agent trust" },
];

/** Decorative glyph per connection state (the word itself is the accessible text). */
const CONN_GLYPH: Record<ConnState, string> = {
  live: "●",
  polling: "◐",
  stale: "◌",
  offline: "○",
};

type Theme = "dark" | "light";

function getInitialTheme(): Theme {
  try {
    const saved = localStorage.getItem("argus-theme") as Theme | null;
    if (saved === "dark" || saved === "light") return saved;
    if (window.matchMedia("(prefers-color-scheme: light)").matches) return "light";
  } catch {}
  return "dark";
}

function mergeSnapshot(prev: Map<string, Claim>, incoming: Claim[]): Map<string, Claim> {
  void prev;
  return new Map(incoming.map((c) => [c.claim_id, c]));
}

function mergeUpdate(prev: Map<string, Claim>, c: Claim): Map<string, Claim> {
  const next = new Map(prev);
  next.set(c.claim_id, c);
  return next;
}

function fmtClock(ts: number | null): string {
  return ts === null ? "unknown" : new Date(ts).toLocaleTimeString();
}

export default function App() {
  const [claims, setClaims] = useState<Map<string, Claim>>(new Map());
  const [conn, setConn] = useState<ConnState>("offline");
  const [lastSuccess, setLastSuccess] = useState<number | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [trust, setTrust] = useState<TrustScore[]>([]);
  // Session-long weight history per `${agent_id}:${claim_type}` for sparklines.
  const [trustHistory, setTrustHistory] = useState<Record<string, number[]>>({});
  const [tab, setTab] = useState<Tab>("feed");
  const [statusFilter, setStatusFilter] = useState<"all" | ClaimStatus>("all");
  const [typeFilter, setTypeFilter] = useState<"all" | ClaimType>("all");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [theme, setTheme] = useState<Theme>(() => getInitialTheme());

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    try {
      localStorage.setItem("argus-theme", theme);
    } catch {}
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", theme === "light" ? "#f1f5f9" : "#0F172A");
  }, [theme]);

  // Re-render every 30 s so relative timestamps ("3m ago") keep ticking.
  const [, bumpTick] = useState(0);

  useEffect(
    () =>
      openClaimSocket({
        snapshot: (cs) => setClaims((prev) => mergeSnapshot(prev, cs)),
        update: (c) => setClaims((prev) => mergeUpdate(prev, c)),
        state: setConn,
        lastSuccess: setLastSuccess,
      }),
    [],
  );

  useEffect(() => {
    const id = window.setInterval(() => bumpTick((n) => n + 1), 30_000);
    return () => window.clearInterval(id);
  }, []);

  // Health + trust refresh on an interval (cheap reads).
  useEffect(() => {
    let alive = true;
    const tick = async (): Promise<void> => {
      try {
        const [h, t] = await Promise.all([api.health(), api.trust()]);
        if (!alive) return;
        setHealth(h);
        setTrust(t.trust_scores);
        setTrustHistory((prev) => {
          const next = { ...prev };
          for (const s of t.trust_scores) {
            const key = `${s.agent_id}:${s.claim_type}`;
            next[key] = [...(next[key] ?? []), s.weight].slice(-48);
          }
          return next;
        });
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
  // Human-review queue is urgency-first: severity desc, stalest update breaks ties.
  const queue = useMemo(() => all.filter((c) => c.status === "escalated").sort(byUrgency), [all]);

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

  const connClass = conn === "offline" ? "" : ` ${conn}`;

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">◉</span>
          <span className="brand-name">ARGUS</span>
          <span className="brand-sub">multi-agent crisis intelligence</span>
        </div>
        <div className="stats">
          {(Object.keys(counts) as ClaimStatus[]).map((s) => (
            <span key={s} className="stat">
              <span className="dot" aria-hidden="true" style={{ background: STATUS_COLOR[s] }} />
              {counts[s]} <em>{s}</em>
            </span>
          ))}
          <span className={`conn${connClass}`} role="status">
            <span aria-hidden="true">{CONN_GLYPH[conn]}</span> {conn}
          </span>
          {health && (
            <span className="stat agents-count" title={health.agents.join(", ")}>
              <span aria-hidden="true">⚙</span> {health.agents.length} agents ·{" "}
              {health.connectors} feeds
            </span>
          )}
          <button
            type="button"
            className="theme-toggle"
            aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
            title={`Switch to ${theme === "dark" ? "light" : "dark"} theme (current: ${theme})`}
            onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
          >
            <span aria-hidden="true">{theme === "dark" ? "☀" : "☾"}</span>
          </button>
        </div>
      </header>

      {conn === "stale" && (
        <div className="conn-banner" role="status" aria-live="polite">
          Live feed unavailable — showing data as of {fmtClock(lastSuccess)}
        </div>
      )}

      <Walkthrough />

      <main className="main">
        <ErrorBoundary>
          <section className="map-wrap">
            <MapView claims={filtered} selectedId={selectedId} onSelect={setSelectedId} theme={theme} />
          </section>

          <aside className="sidebar">
            <div className="filters">
              <select
                aria-label="Filter by status"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value as typeof statusFilter)}
              >
                {STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {s === "all" ? "all statuses" : s}
                  </option>
                ))}
              </select>
              <select
                aria-label="Filter by type"
                value={typeFilter}
                onChange={(e) => setTypeFilter(e.target.value as typeof typeFilter)}
              >
                {TYPES.map((t) => (
                  <option key={t} value={t} aria-label={t === "all" ? undefined : t}>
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
                  {t.id === "queue" && queue.length > 0 && (
                    <span className="badge">{queue.length}</span>
                  )}
                </button>
              ))}
            </nav>

            <div className="tab-body">
              {tab === "feed" && (
                <Feed
                  claims={filtered}
                  selectedId={selectedId}
                  onSelect={setSelectedId}
                  hasAnyClaims={all.length > 0}
                />
              )}
              {tab === "queue" && (
                <Feed
                  claims={queue}
                  selectedId={selectedId}
                  onSelect={setSelectedId}
                  hasAnyClaims={all.length > 0}
                />
              )}
              {tab === "agents" && <AgentsTab trust={trust} history={trustHistory} />}
            </div>

            <Timeline claims={all} />
          </aside>

          {selectedId && (
            <ClaimDrawer claimId={selectedId} onClose={() => setSelectedId(null)} onActed={act} />
          )}
        </ErrorBoundary>
      </main>
    </div>
  );
}
