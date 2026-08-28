import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import AgentsTab from "./AgentsTab";
import type { TrustScore } from "../types";

const trust: TrustScore[] = [
  { agent_id: "seismic", claim_type: "earthquake", weight: 0.9, updates: 12 },
  { agent_id: "social", claim_type: "earthquake", weight: 0.3, updates: 4 },
];

describe("AgentsTab", () => {
  it("shows the empty state before any trust updates", () => {
    render(<AgentsTab trust={[]} />);
    expect(screen.getByText(/no trust updates yet/i)).toBeInTheDocument();
  });

  it("sorts agents by weight descending and shows values", () => {
    render(<AgentsTab trust={[trust[1], trust[0]]} />);
    const ids = screen.getAllByText(/^(seismic|social)$/);
    expect(ids.map((el) => el.textContent)).toEqual(["seismic", "social"]);
    expect(screen.getByText("0.90")).toBeInTheDocument();
    expect(screen.getByText("0.30")).toBeInTheDocument();
    expect(screen.getByText("n=12")).toBeInTheDocument();
  });

  it("marks low-trust bars with data-low", () => {
    render(<AgentsTab trust={trust} />);
    const low = document.querySelector('[data-low]');
    expect(low).not.toBeNull();
  });

  it("renders a sparkline from session history, placeholder without", () => {
    render(<AgentsTab trust={trust} history={{ "seismic:earthquake": [0.5, 0.7, 0.9] }} />);
    expect(screen.getByLabelText("trust trend: 0.50 → 0.90")).toBeInTheDocument();
    // social has no recorded history yet
    expect(screen.getByLabelText("not enough history yet")).toBeInTheDocument();
  });
});
