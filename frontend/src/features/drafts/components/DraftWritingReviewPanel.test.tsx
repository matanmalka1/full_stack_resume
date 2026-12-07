import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { WritingReviewReport } from "@/api/contracts";
import { DraftWritingReviewPanel } from "./DraftWritingReviewPanel";

const HASH = "a".repeat(64);

const review = (findings: WritingReviewReport["findings"]): WritingReviewReport => ({
  code: "writing_review",
  document_hash: HASH,
  findings,
});

const props = (overrides: Partial<Parameters<typeof DraftWritingReviewPanel>[0]> = {}) => ({
  available: true,
  disabled: false,
  error: null,
  onShowClaim: vi.fn(),
  onStart: vi.fn(),
  pending: false,
  review: null,
  ...overrides,
});

/* The writing review is advice beside the lines: it starts an Operation, lists what the
   reader may want to change, and opens the line a finding names. */
describe("DraftWritingReviewPanel", () => {
  it("is not drawn when the action is not offered and there is no review", () => {
    const { container } = render(<DraftWritingReviewPanel {...props({ available: false })} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("starts a review", () => {
    const onStart = vi.fn();
    render(<DraftWritingReviewPanel {...props({ onStart })} />);
    fireEvent.click(screen.getByRole("button", { name: "בדיקה עם AI" }));
    expect(onStart).toHaveBeenCalledOnce();
  });

  it("lists each finding and opens the line it names", () => {
    const onShowClaim = vi.fn();
    render(
      <DraftWritingReviewPanel
        {...props({
          onShowClaim,
          review: review([
            { claim_id: "c1", code: "weak-opener", note: "פתחו בפועל פעולה.", text: "Responsible for renewals" },
            { claim_id: "c2", code: "first-person", note: "בלי גוף ראשון.", text: "ניהלתי לקוחות" },
          ]),
        })}
      />,
    );
    const list = screen.getByRole("list", { name: "הערות על הניסוח" });
    expect(list.querySelectorAll("li")).toHaveLength(2);
    expect(screen.getByText("פתיחה חלשה")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "בדיקה חוזרת" })).toBeInTheDocument();

    fireEvent.click(screen.getByText("בלי גוף ראשון."));
    expect(onShowClaim).toHaveBeenCalledWith("c2");
  });

  it("says so when the review found nothing", () => {
    render(<DraftWritingReviewPanel {...props({ review: review([]) })} />);
    expect(screen.getByText("לא נמצא ניסוח חלש בגרסה הזו.")).toBeInTheDocument();
  });
});
