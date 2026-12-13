import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { DraftClaim, DraftFact } from "@/api/contracts";
import { DraftClaimRow } from "./DraftClaimRow";
import type { DraftClaimActions } from "../model/drafts.types";

/* The one behavior in question: editing a line disconnects it from its canonical fact,
   and until now nothing on screen said so or offered a way back. */

const claim: DraftClaim = {
  claim_id: "claim-1",
  claim_type: "canonical",
  fact_ids: ["fact-1"],
  style: "paragraph",
  text: "מפתח/ת Full-Stack עם חמש שנות ניסיון.",
};

const facts: DraftFact[] = [{ fact_id: "fact-1", linked_claim_ids: ["claim-1"], text: "חמש שנות ניסיון" }];

const reviewedClaim: DraftClaim = {
  ...claim,
  claim_type: "reviewed",
  text: "בניית מערכות Full-Stack במשך חמש שנים.",
  review_evidence: {
    policy_version: "semantic-claim-support-v1",
    assertions: [
      {
        claim_quote: "במשך חמש שנים",
        fact_ids: ["fact-1"],
        source_quotes: ["חמש שנות ניסיון"],
      },
    ],
  },
};

const actions = (overrides: Partial<DraftClaimActions> = {}): DraftClaimActions => ({
  onAdd: vi.fn(),
  onCommit: vi.fn(),
  onEdit: vi.fn(),
  onRegenerate: vi.fn(),
  onReview: vi.fn(),
  onRemove: vi.fn(),
  regenerationDisabled: false,
  locked: false,
  ...overrides,
});

const openEditor = () => fireEvent.click(screen.getByRole("button", { name: "עריכת השורה" }));

describe("DraftClaimRow", () => {
  it("shows no disconnect warning before the text changes", () => {
    render(<DraftClaimRow actions={actions()} claim={claim} facts={facts} removal={{ route: "none" }} />);
    openEditor();
    expect(screen.queryByText("השורה מנותקת מהעובדה הקנונית")).not.toBeInTheDocument();
  });

  it("warns once the typed text diverges from the line the edit opened with", () => {
    render(<DraftClaimRow actions={actions()} claim={claim} facts={facts} removal={{ route: "none" }} />);
    openEditor();
    fireEvent.change(screen.getByRole("textbox", { name: "טקסט השורה" }), { target: { value: "ניסוח חדש" } });
    expect(screen.getByText("השורה מנותקת מהעובדה הקנונית")).toBeInTheDocument();
  });

  it("reverts to the original text and commits it, rather than a re-derived value", () => {
    const rowActions = actions();
    render(<DraftClaimRow actions={rowActions} claim={claim} facts={facts} removal={{ route: "none" }} />);
    openEditor();
    const textbox = screen.getByRole("textbox", { name: "טקסט השורה" });
    fireEvent.change(textbox, { target: { value: "ניסוח חדש" } });

    fireEvent.click(screen.getByRole("button", { name: "שחזור הטקסט הקודם" }));

    expect(textbox).toHaveValue(claim.text);
    expect(rowActions.onEdit).toHaveBeenLastCalledWith(claim, claim.text);
    expect(rowActions.onCommit).toHaveBeenCalled();
    expect(screen.queryByText("השורה מנותקת מהעובדה הקנונית")).not.toBeInTheDocument();
  });

  it("explains reviewed wording and warns that editing invalidates that review", () => {
    render(<DraftClaimRow actions={actions()} claim={reviewedClaim} facts={facts} removal={{ route: "none" }} />);

    fireEvent.click(screen.getByText("למה הניסוח אושר?"));
    expect(screen.getByText(/זו בדיקת תמיכה של המודל/)).toBeInTheDocument();
    expect(screen.getByText("מקור: חמש שנות ניסיון")).toBeInTheDocument();

    openEditor();
    fireEvent.change(screen.getByRole("textbox", { name: "טקסט השורה" }), { target: { value: "ניסוח חדש" } });
    expect(screen.getByText("העריכה מבטלת את הביקורת הקודמת")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "שחזור הנוסח שנבדק" })).toBeInTheDocument();
  });

  it("offers a pending line with facts a review of its own wording, and folds the English reason", () => {
    const rowActions = actions();
    const pending: DraftClaim = {
      ...claim,
      claim_type: "pending",
      pending_reason: "derived wording must preserve one or more complete canonical clauses",
      text: "ניסוח שכתבתי בעצמי.",
    };
    render(<DraftClaimRow actions={rowActions} claim={pending} facts={facts} removal={{ route: "none" }} />);

    expect(screen.getByText(pending.pending_reason ?? "")).not.toBeVisible();
    /* Keeping the line is what opens the ways to give it something to stand on. */
    expect(screen.queryByRole("button", { name: "בדיקת הניסוח מול העובדות" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "השארה" }));
    fireEvent.click(screen.getByRole("button", { name: "בדיקת הניסוח מול העובדות" }));
    expect(rowActions.onReview).toHaveBeenCalledWith(pending);
  });

  it("says where a line came from and which requirement it answers", () => {
    render(
      <DraftClaimRow
        actions={actions()}
        answers={["Python", "FastAPI"]}
        claim={claim}
        facts={facts}
        removal={{ route: "none" }}
      />,
    );

    // The requirement is its own element, so a phone can cut it alone; the words read as one.
    expect(screen.getByText("Python").parentElement).toHaveTextContent("עונה על Python ועוד 1");
  });

  it("offers no wording review for a pending headline", () => {
    render(
      <DraftClaimRow
        actions={actions()}
        claim={{ ...claim, claim_type: "pending", style: "headline" }}
        facts={facts}
        removal={{ route: "none" }}
      />,
    );

    expect(screen.queryByRole("button", { name: "בדיקת הניסוח מול העובדות" })).not.toBeInTheDocument();
  });

  it("does not remove the line until the confirmation dialog is accepted", () => {
    const rowActions = actions();
    render(<DraftClaimRow actions={rowActions} claim={claim} facts={facts} removal={{ route: "patch" }} />);

    fireEvent.click(screen.getByRole("button", { name: "הסרת השורה" }));
    expect(rowActions.onRemove).not.toHaveBeenCalled();

    const dialog = screen.getByRole("dialog", { name: "הסרת השורה?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "אישור ההסרה" }));

    expect(rowActions.onRemove).toHaveBeenCalledWith(claim);
  });

  it("closes the confirmation dialog on cancel without removing the line", () => {
    const rowActions = actions();
    render(<DraftClaimRow actions={rowActions} claim={claim} facts={facts} removal={{ route: "patch" }} />);

    fireEvent.click(screen.getByRole("button", { name: "הסרת השורה" }));
    const dialog = screen.getByRole("dialog", { name: "הסרת השורה?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "ביטול" }));

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(rowActions.onRemove).not.toHaveBeenCalled();
  });

  it("moves a row only in an available direction", () => {
    const onMove = vi.fn();
    render(
      <DraftClaimRow
        actions={actions()}
        claim={claim}
        facts={facts}
        move={{ canMoveDown: true, canMoveUp: false, onMove }}
        removal={{ route: "none" }}
      />,
    );

    expect(screen.getByRole("button", { name: "הזזת השורה למעלה" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "הזזת השורה למטה" }));
    expect(onMove).toHaveBeenCalledWith(1);
  });
});
