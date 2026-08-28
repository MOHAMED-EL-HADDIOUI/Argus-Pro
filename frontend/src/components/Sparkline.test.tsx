import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import Sparkline from "./Sparkline";

describe("Sparkline", () => {
  it("renders a labelled placeholder with fewer than two points", () => {
    render(<Sparkline values={[0.5]} />);
    expect(screen.getByLabelText("not enough history yet")).toBeInTheDocument();
    expect(document.querySelector("polyline")).toBeNull();
  });

  it("draws a polyline and labels first → last values", () => {
    render(<Sparkline values={[0.3, 0.6, 0.9]} />);
    expect(screen.getByLabelText("trust trend: 0.30 → 0.90")).toBeInTheDocument();
    const line = document.querySelector("polyline");
    expect(line).not.toBeNull();
    expect(line!.getAttribute("points")!.split(" ")).toHaveLength(3);
  });

  it("clamps out-of-range values into the plot area", () => {
    render(<Sparkline values={[1.4, -0.2]} width={10} height={20} />);
    const line = document.querySelector("polyline");
    // clamped: first point at top edge (y=0), second at bottom edge (y=20)
    expect(line!.getAttribute("points")).toBe("0.0,0.0 10.0,20.0");
  });
});
