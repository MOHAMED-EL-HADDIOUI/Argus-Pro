// Types mirroring argus.api.schemas — kept in sync by hand (the surface is small).

export type ClaimStatus = "pending" | "verified" | "rejected" | "escalated";
export type ClaimType = "earthquake" | "flood" | "fire" | "storm" | "other";
export type Tab = "feed" | "queue" | "agents";

/**
 * Connection health of the live feed. "stale" is terminal-ish: polling keeps
 * running at 10 s, but every transport is failing so data may be outdated.
 */
export type ConnState = "live" | "polling" | "stale" | "offline";

export interface PlanItem {
  action?: string;
  asset?: string;
  eta_minutes?: number;
  priority?: number;
  rationale?: string;
  [key: string]: unknown;
}

export interface CriticFlag {
  kind?: string;
  detail?: string;
  penalty?: number;
  [key: string]: unknown;
}

/** Shape of ClaimOut / claim_update frames from /stream/claims. */
export interface Claim {
  claim_id: string;
  claim_type: ClaimType;
  status: ClaimStatus;
  lat: number;
  lon: number;
  geohash: string;
  first_seen: string;
  last_updated: string;
  verification_score: number;
  modalities: string[];
  summary: string;
  severity: number;
  n_observations: number;
  critic_flags: CriticFlag[];
  plan: PlanItem[];
}

export interface Observation {
  observation_id?: string;
  agent_id: string;
  modality: string;
  claim_type: ClaimType;
  confidence: number;
  specificity?: string;
  severity?: number;
  summary: string;
  ts: string;
  extras?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface TraceSpan {
  agent_id: string;
  stage: string;
  detail: string | Record<string, unknown>;
  ts: string;
}

export interface HumanReview {
  reviewer: string;
  decision: string;
  note?: string;
  ts?: string;
  [key: string]: unknown;
}

/** Shape of ClaimDetailOut from GET /claims/{id}. */
export interface ClaimDetail extends Claim {
  observations: Observation[];
  human_review: HumanReview | null;
  simulation: Record<string, unknown> | null;
  alerts_sent: string[];
  verified_at: string | null;
  traces: TraceSpan[];
}

/** Observation as annotated by GET /claims/{id}/evidence — trust weight and
 *  contribution (trust × confidence) are computed server-side at review time. */
export interface EvidenceObservation extends Observation {
  trust_weight: number;
  contribution: number;
}

export interface EvidenceTrace {
  ts: string;
  agent_id: string;
  stage: string;
  detail: string | Record<string, unknown>;
}

/** Shape of GET /claims/{id}/evidence — the public proof trail. */
export interface Evidence {
  claim_id: string;
  claim_type: ClaimType;
  status: ClaimStatus;
  verification_score: number;
  penalized_score: number;
  effective_score: number;
  modalities: string[];
  summary: string;
  critic_flags: CriticFlag[];
  human_review: HumanReview | null;
  alerts_sent: string[];
  verified_at: string | null;
  observations: EvidenceObservation[];
  timeline: EvidenceTrace[];
}

export interface TrustScore {
  agent_id: string;
  claim_type: string;
  weight: number;
  updates: number;
  last_outcome?: string | null;
}

export interface Health {
  status: string;
  service: string;
  version: string;
  claims: Record<string, number>;
  connectors: number;
  agents: string[];
}

export const TYPE_ICON: Record<ClaimType, string> = {
  earthquake: "💥",
  flood: "🌊",
  fire: "🔥",
  storm: "🌪️",
  other: "📍",
};

/** Canonical status palette — single source of truth for dots, chips, legend. */
export const STATUS_HEX: Record<ClaimStatus, string> = {
  verified: "#22c55e",
  pending: "#eab308",
  escalated: "#f97316",
  rejected: "#64748b",
};

/** Alias kept for existing call sites; both names share one table. */
export const STATUS_COLOR = STATUS_HEX;

/**
 * Marker-stroke palette — higher-contrast hues so status stays readable even
 * when fill opacity alone is ambiguous against the dark basemap.
 */
export const STATUS_STROKE: Record<ClaimStatus, string> = {
  verified: "#22c55e",
  pending: "#f59e0b",
  escalated: "#f97316",
  rejected: "#ef4444",
};
