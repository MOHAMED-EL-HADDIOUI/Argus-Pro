import { describe, expect, it } from "vitest";
import { byRecency, byUrgency } from "./sort";
import type { Claim } from "./types";

function claim(over: Partial<Claim> = {}): Claim {
  return {
    claim_id: "c",
    claim_type: "other",
    status: "escalated",
    lat: 0,
    lon: 0,
    geohash: "zz",
    first_seen: "2026-01-01T00:00:00Z",
    last_updated: "2026-01-01T00:00:00Z",
    verification_score: 0.5,
    modalities: [],
    summary: "",
    severity: 0.5,
    n_observations: 1,
    critic_flags: [],
    plan: [],
    ...over,
  };
}

describe("queue ordering", () => {
  it("byUrgency sorts by severity descending", () => {
    const hot = claim({ claim_id: "hot", severity: 0.9 });
    const mild = claim({ claim_id: "mild", severity: 0.2 });
    expect([mild, hot].sort(byUrgency).map((c) => c.claim_id)).toEqual(["hot", "mild"]);
  });

  it("byUrgency breaks severity ties by oldest update first", () => {
    const newer = claim({ claim_id: "newer", severity: 0.7, last_updated: "2026-01-01T02:00:00Z" });
    const older = claim({ claim_id: "older", severity: 0.7, last_updated: "2026-01-01T01:00:00Z" });
    expect([older, newer].sort(byUrgency).map((c) => c.claim_id)).toEqual(["older", "newer"]);
  });

  it("byRecency keeps the plain feed newest-first", () => {
    const a = claim({ claim_id: "a", last_updated: "2026-01-01T01:00:00Z" });
    const b = claim({ claim_id: "b", last_updated: "2026-01-01T03:00:00Z" });
    expect([a, b].sort(byRecency).map((c) => c.claim_id)).toEqual(["b", "a"]);
  });
});
