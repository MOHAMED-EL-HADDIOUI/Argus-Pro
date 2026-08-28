import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import Walkthrough from "./Walkthrough";

const STORAGE_KEY = "argus.walkthrough.dismissed.v1";

describe("Walkthrough", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("shows the three-step banner on first visit", () => {
    render(<Walkthrough />);
    expect(screen.getByRole("note")).toBeInTheDocument();
    expect(screen.getByText(/1 · Watch/)).toBeInTheDocument();
    expect(screen.getByText(/2 · Review/)).toBeInTheDocument();
    expect(screen.getByText(/3 · Audit/)).toBeInTheDocument();
  });

  it("dismisses and persists the choice", () => {
    render(<Walkthrough />);
    fireEvent.click(screen.getByLabelText("Dismiss walkthrough"));
    expect(screen.queryByRole("note")).toBeNull();
    expect(window.localStorage.getItem(STORAGE_KEY)).toBe("1");
  });

  it("stays hidden once previously dismissed", () => {
    window.localStorage.setItem(STORAGE_KEY, "1");
    render(<Walkthrough />);
    expect(screen.queryByRole("note")).toBeNull();
  });

  it("still renders when localStorage throws (private mode)", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("denied");
    });
    render(<Walkthrough />);
    expect(screen.getByRole("note")).toBeInTheDocument();
  });
});
