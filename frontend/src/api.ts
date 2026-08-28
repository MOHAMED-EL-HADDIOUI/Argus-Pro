import type { Claim, ClaimDetail, ConnState, Evidence, Health, TrustScore } from "./types";

const BASE: string = import.meta.env.VITE_ARGUS_API ?? "/api";

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}${path}`);
  if (!res.ok) throw new Error(`GET ${path}: ${res.status}`);
  return res.json() as Promise<T>;
}

export const api = {
  health: (): Promise<Health> => get<Health>("/health"),

  claims: (params: Record<string, string> = {}): Promise<{ count: number; claims: Claim[] }> => {
    const qs = new URLSearchParams(params).toString();
    return get(`/claims${qs ? `?${qs}` : ""}`);
  },

  claim: (id: string): Promise<ClaimDetail> => get<ClaimDetail>(`/claims/${id}`),

  evidence: (id: string): Promise<Evidence> => get<Evidence>(`/claims/${id}/evidence`),

  trust: (): Promise<{ trust_scores: TrustScore[] }> => get("/agents/trust"),

  review: async (
    id: string,
    decision: "confirm" | "reject",
    note = "",
    reviewer = "ops",
  ): Promise<void> => {
    const res = await fetch(`${BASE}/claims/${id}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reviewer, decision, note }),
    });
    if (!res.ok) throw new Error(`review ${id}: ${res.status}`);
  },
};

/** Failed WS attempts before we degrade to REST polling. */
const DEGRADE_AFTER = 4;
/** Consecutive total failures (WS attempts + poll ticks) before going stale. */
const STALE_AFTER = 6;
const POLL_MS = 10_000;

/**
 * Live claim feed over the /stream/claims WebSocket with automatic reconnect,
 * degrading to 10 s REST polling after four failed attempts. After six
 * consecutive total failures across both transports the connection reports
 * "stale": polling keeps running, and `lastSuccess` carries the timestamp of
 * the most recent successful update so the UI can say how old the data is.
 * Returns a cleanup fn.
 */
export function openClaimSocket(handlers: {
  snapshot: (claims: Claim[]) => void;
  update: (claim: Claim) => void;
  state: (state: ConnState) => void;
  lastSuccess?: (ts: number) => void;
}): () => void {
  let stopped = false;
  let attempt = 0;
  let failures = 0;
  let state: ConnState = "offline";
  let ws: WebSocket | null = null;
  let pollTimer: number | null = null;

  const setState = (next: ConnState): void => {
    if (state === next) return;
    state = next;
    handlers.state(next);
  };

  /** Any success — socket or poll — resets the failure streak and exits stale. */
  const noteSuccess = (via: "ws" | "poll"): void => {
    failures = 0;
    setState(via === "ws" ? "live" : "polling");
    handlers.lastSuccess?.(Date.now());
  };

  const noteFailure = (): void => {
    failures += 1;
    if (failures >= STALE_AFTER) setState("stale"); // keep polling, flag staleness
  };

  const startPolling = (): void => {
    if (pollTimer !== null) return;
    if (state !== "stale") setState("polling");
    const tick = async (): Promise<void> => {
      try {
        const { claims } = await api.claims({ limit: "300" });
        handlers.snapshot(claims);
        noteSuccess("poll");
      } catch {
        noteFailure(); // transient — keep polling
      }
    };
    void tick();
    pollTimer = window.setInterval(tick, POLL_MS);
  };

  const stopPolling = (): void => {
    if (pollTimer !== null) {
      window.clearInterval(pollTimer);
      pollTimer = null;
    }
  };

  const connect = (): void => {
    if (stopped) return;
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const base = import.meta.env.VITE_ARGUS_WS ?? `${proto}://${location.host}`;
    ws = new WebSocket(`${base}/stream/claims`);
    ws.onopen = () => {
      attempt = 0;
      stopPolling();
      noteSuccess("ws");
    };
    ws.onmessage = (ev: MessageEvent<string>) => {
      try {
        const msg = JSON.parse(ev.data) as
          | { type: "snapshot"; claims: Claim[] }
          | { type: "claim_update"; claim: Claim };
        if (msg.type === "snapshot") handlers.snapshot(msg.claims);
        else handlers.update(msg.claim);
      } catch {
        /* ignore malformed frame */
      }
    };
    ws.onclose = () => {
      if (stopped) return;
      attempt += 1;
      noteFailure();
      if (attempt >= DEGRADE_AFTER) startPolling(); // degrade but keep retrying
      const delay = Math.min(500 * 2 ** attempt, 5_000);
      window.setTimeout(connect, delay);
    };
    ws.onerror = () => ws?.close();
  };

  connect();
  return () => {
    stopped = true;
    stopPolling();
    ws?.close();
  };
}
