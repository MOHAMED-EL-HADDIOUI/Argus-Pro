import { useState } from "react";

const STORAGE_KEY = "argus.walkthrough.dismissed.v1";

function loadDismissed(): boolean {
  try {
    return window.localStorage.getItem(STORAGE_KEY) === "1";
  } catch {
    return false; // storage unavailable (private mode) — show the banner
  }
}

/** One-time onboarding banner; dismissal persists in localStorage. */
export default function Walkthrough() {
  const [dismissed, setDismissed] = useState(loadDismissed);
  if (dismissed) return null;

  const dismiss = (): void => {
    setDismissed(true);
    try {
      window.localStorage.setItem(STORAGE_KEY, "1");
    } catch {
      /* storage unavailable — dismissal lasts this session only */
    }
  };

  return (
    <div className="walkthrough" role="note">
      <ol className="walkthrough-steps">
        <li>
          <strong>1 · Watch</strong> — live map + feed; claims verify only with ≥ 2 independent
          modalities agreeing.
        </li>
        <li>
          <strong>2 · Review</strong> — uncertain claims escalate to the review queue for a human
          decision.
        </li>
        <li>
          <strong>3 · Audit</strong> — every claim carries a public evidence trail: observations,
          trust weights, critic flags, traces.
        </li>
      </ol>
      <button
        type="button"
        className="icon-btn"
        onClick={dismiss}
        aria-label="Dismiss walkthrough"
        title="Dismiss walkthrough"
      >
        ✕
      </button>
    </div>
  );
}
