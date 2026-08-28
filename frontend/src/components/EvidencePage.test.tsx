import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import EvidencePage from "./EvidencePage";
import type { Evidence } from "../types";

const evidence: Evidence = {
  claim_id: "abc123",
  claim_type: "earthquake",
  status: "verified",
  verification_score: 0.83,
  penalized_score: 0.79,
  effective_score: 0.79,
  modalities: ["seismic", "social"],
  summary: "M5.8 near Marrakech",
  critic_flags: [
    { kind: "contradiction", detail: "one agent reported no shaking", penalty: 0.85 },
  ],
  human_review: null,
  alerts_sent: ["webhook:slack-ops"],
  verified_at: "2026-01-01T00:20:00Z",
  observations: [
    {
      observation_id: "o1",
      agent_id: "seismic-1",
      modality: "seismic",
      claim_type: "earthquake",
      confidence: 0.9,
      summary: "USGS M5.8 event",
      ts: "2026-01-01T00:05:00Z",
      trust_weight: 0.8,
      contribution: 0.72,
    },
    {
      observation_id: "o2",
      agent_id: "social-1",
      modality: "social",
      claim_type: "earthquake",
      confidence: 0.7,
      summary: "cluster of felt reports",
      ts: "2026-01-01T00:08:00Z",
      trust_weight: 0.5,
      contribution: 0.35,
    },
  ],
  timeline: [
    { ts: "2026-01-01T00:05:00Z", agent_id: "ingest", stage: "ingest", detail: "usgs feed event" },
    { ts: "2026-01-01T00:15:00Z", agent_id: "mesh", stage: "verify", detail: "consensus 0.83" },
  ],
};

function renderAt(id: string) {
  return render(
    <MemoryRouter initialEntries={[`/claims/${id}`]}>
      <Routes>
        <Route path="/claims/:claimId" element={<EvidencePage />} />
      </Routes>
    </MemoryRouter>,
  );
}

function stubFetch(impl: (url: string) => unknown) {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => impl(url)));
}

describe("EvidencePage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders the full proof trail from the evidence endpoint", async () => {
    stubFetch(() => ({ ok: true, json: async () => evidence }));
    renderAt("abc123");

    expect(await screen.findByText("M5.8 near Marrakech")).toBeInTheDocument();
    expect(screen.getByText("83%")).toBeInTheDocument();
    // penalized + effective both render 79%
    expect(screen.getAllByText("79%")).toHaveLength(2);
    expect(screen.getByRole("img", { name: "effective score 79%" })).toBeInTheDocument();

    // per-observation trust weight and contribution
    expect(screen.getByText("w=0.80")).toBeInTheDocument();
    expect(screen.getByText(/contribution 0.720/)).toBeInTheDocument();
    expect(screen.getByText(/contribution 0.350/)).toBeInTheDocument();

    // critic flag with its penalty
    expect(screen.getByText("contradiction")).toBeInTheDocument();
    expect(screen.getByText("×0.85")).toBeInTheDocument();

    // timeline detail spans
    expect(screen.getByText("usgs feed event")).toBeInTheDocument();
    expect(screen.getByText(/consensus 0.83/)).toBeInTheDocument();

    // audit footer points at the endpoint it rendered from
    expect(screen.getByText(/GET \/claims\/abc123\/evidence/)).toBeInTheDocument();
  });

  it("shows a dedicated claim-not-found state on 404", async () => {
    stubFetch(() => ({ ok: false, status: 404, json: async () => ({}) }));
    renderAt("missing");

    expect(await screen.findByRole("heading", { name: "claim not found" })).toBeInTheDocument();
    expect(screen.getByText("missing")).toBeInTheDocument();
  });

  it("shows a generic unavailable state on other errors", async () => {
    stubFetch(() => ({ ok: false, status: 500, json: async () => ({}) }));
    renderAt("abc123");

    expect(await screen.findByRole("heading", { name: "evidence unavailable" })).toBeInTheDocument();
    expect(screen.getByText(/: 500/)).toBeInTheDocument();
  });
});
