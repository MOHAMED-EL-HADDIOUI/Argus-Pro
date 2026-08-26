import type { Claim } from "./types";

/** Plain recency — newest first. Used by the live feed. */
export function byRecency(a: Claim, b: Claim): number {
  return Date.parse(b.last_updated) - Date.parse(a.last_updated);
}

/**
 * Review-queue urgency — most severe claim first; on severity ties the stalest
 * update wins (it has been waiting the longest). The plain feed stays recency.
 */
export function byUrgency(a: Claim, b: Claim): number {
  return b.severity - a.severity || Date.parse(a.last_updated) - Date.parse(b.last_updated);
}
