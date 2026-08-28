import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import ClaimDrawer from "./ClaimDrawer";
import type { ClaimDetail } from "../types";

const detail: ClaimDetail = {
  claim_id: "c1",
  claim_type: "earthquake",
  status: "escalated",
  lat: 31.06,
  lon: -8.4,
  geohash: "evp1",
  first_seen: "2026-01-01T00:00:00Z",
  last_updated: "2026-01-01T00:10:00Z",
  verification_score: 0.42,
  modalities: ["seismic"],
  summary: "M5.8 near Marrakech",
  severity: 0.8,
  n_observations: 2,
  critic_flags: [{ kind: "contradiction", detail: "sources disagree", penalty: 0.85 }],
  plan: [],
  observations: [],
  human_review: null,
  simulation: null,
  alerts_sent: [],
  verified_at: null,
  traces: [],
};

// vi.mock factories run before the module body, so shared mocks live in vi.hoisted.
const { reviewMock } = vi.hoisted(() => ({
  reviewMock: vi.fn(() => Promise.resolve()),
}));

vi.mock("../api", () => ({
  api: {
    claim: vi.fn(() => Promise.resolve(detail)),
    review: reviewMock,
  },
}));

describe("ClaimDrawer", () => {
  // The drawer links out to /claims/:id, so it needs router context.
  function renderDrawer(props: {
    claimId: string;
    onClose: () => void;
    onActed: (id: string, decision: "confirm" | "reject") => void;
  }) {
    return render(
      <MemoryRouter>
        <ClaimDrawer {...props} />
      </MemoryRouter>,
    );
  }

  it("is a modal dialog: labelled, focus moves in, Escape closes", async () => {
    const onClose = vi.fn();
    renderDrawer({ claimId: "c1", onClose, onActed: () => {} });

    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(dialog).toHaveAttribute("aria-labelledby", "claim-drawer-title");

    await screen.findByRole("heading", { level: 2, name: /earthquake · evp1/i });
    expect(screen.getByText(/Verified ≥70% with ≥2 independent modalities/i)).toBeInTheDocument();
    expect(screen.getByText(/Each contradiction multiplies the score by 0\.85/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /full evidence trail/i })).toHaveAttribute(
      "href",
      "/claims/c1",
    );

    // Focus moved into the drawer (the close button) on open…
    expect(screen.getByRole("button", { name: /close details/i })).toHaveFocus();

    // …and Escape closes it.
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("collects reviewer + note and submits them with the decision", async () => {
    const onActed = vi.fn();
    renderDrawer({ claimId: "c1", onClose: () => {}, onActed });

    const reviewer = await screen.findByLabelText("Reviewer name");
    const note = screen.getByLabelText("Review note");
    expect(reviewer).toHaveAttribute("maxlength", "120");
    expect(note).toHaveAttribute("maxlength", "2000");

    fireEvent.change(reviewer, { target: { value: "ana" } });
    fireEvent.change(note, { target: { value: "confirmed on scene" } });
    fireEvent.click(screen.getByRole("button", { name: /confirm/i }));

    await waitFor(() => expect(onActed).toHaveBeenCalledWith("c1", "confirm"));
    expect(reviewMock).toHaveBeenCalledWith("c1", "confirm", "confirmed on scene", "ana");
  });
});
