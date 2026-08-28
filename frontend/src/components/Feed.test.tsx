import { describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import Feed, { ago } from "./Feed";
import type { Claim } from "../types";

function makeClaim(over: Partial<Claim> = {}): Claim {
  return {
    claim_id: "c1",
    claim_type: "earthquake",
    status: "verified",
    lat: 31.06,
    lon: -8.4,
    geohash: "evp1",
    first_seen: "2026-01-01T00:00:00Z",
    last_updated: "2026-01-01T00:10:00Z",
    verification_score: 0.87,
    modalities: ["seismic"],
    summary: "M5.8 near Marrakech",
    severity: 0.8,
    n_observations: 3,
    critic_flags: [],
    plan: [],
    ...over,
  };
}

describe("ago", () => {
  it("formats seconds / minutes / hours / days", () => {
    const now = Date.parse("2026-01-01T01:00:00Z");
    expect(ago("2026-01-01T01:00:30Z").length).toBeGreaterThan(0);
    // pin Date.now
    const realNow = Date.now;
    Date.now = () => now;
    try {
      expect(ago("2026-01-01T00:59:40Z")).toBe("20s");
      expect(ago("2026-01-01T00:30:00Z")).toBe("30m");
      expect(ago("2026-01-01T00:00:00Z")).toBe("1h");
      expect(ago("2025-12-29T01:00:00Z")).toBe("3d");
    } finally {
      Date.now = realNow;
    }
  });
});

describe("Feed", () => {
  it("shows the empty state when no claims match", () => {
    render(<Feed claims={[]} selectedId={null} onSelect={() => {}} />);
    expect(screen.getByText(/no claims match/i)).toBeInTheDocument();
  });

  it("distinguishes waiting-for-first-signal from filters hiding claims", () => {
    render(<Feed claims={[]} selectedId={null} onSelect={() => {}} hasAnyClaims={false} />);
    expect(screen.getByText(/waiting for the first signals/i)).toBeInTheDocument();
  });

  it("renders rows with score and calls onSelect on click", () => {
    const onSelect = vi.fn();
    render(
      <Feed
        claims={[
          makeClaim(),
          makeClaim({ claim_id: "c2", claim_type: "flood", verification_score: 0.42 }),
        ]}
        selectedId="c2"
        onSelect={onSelect}
      />,
    );
    expect(screen.getAllByText("M5.8 near Marrakech").length).toBeGreaterThan(0);
    expect(screen.getByText("87%")).toBeInTheDocument();
    expect(screen.getByText("42%")).toBeInTheDocument();

    fireEvent.click(screen.getAllByText("M5.8 near Marrakech")[0]);
    expect(onSelect).toHaveBeenCalledWith("c1");

    // selected row is highlighted; its accessible name no longer carries the
    // decorative emoji, so query by content instead.
    const selected = screen.getByRole("button", { name: /42%/ });
    expect(selected.className).toContain("selected");
    const icon = selected.querySelector(".feed-icon");
    expect(icon).toHaveAttribute("aria-hidden", "true");
  });

  it("falls back to a generic icon for unknown claim types", () => {
    render(
      <Feed
        claims={[makeClaim({ claim_type: "alien" as Claim["claim_type"] })]}
        selectedId={null}
        onSelect={() => {}}
      />,
    );
    expect(screen.getByText("❓")).toBeInTheDocument();
  });
});
