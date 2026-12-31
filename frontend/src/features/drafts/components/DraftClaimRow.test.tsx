import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { DraftClaim, DraftFact } from "@/api/contracts";
import { DraftClaimRow } from "./DraftClaimRow";
import type { DraftClaimActions } from "../model/drafts.types";

/* A line may be worded any way the reader wants: the row offers a way back to the wording
   it had, and blocks nothing. */

const claim: DraftClaim = {
  claim_id: "claim-1",
  claim_type: "canonical",
  fact_ids: ["fact-1"],
  style: "paragraph",
  text: "מפתח/ת Full-Stack עם חמש שנות ניסיון.",
};

const facts: DraftFact[] = [{ fact_id: "fact-1", linked_claim_ids: ["claim-1"], text: "חמש שנות ניסיון" }];

const actions = (overrides: Partial<DraftClaimActions> = {}): DraftClaimActions => ({
  onAdd: vi.fn(),
  onCommit: vi.fn(),
  onEdit: vi.fn(),
  onRegenerate: vi.fn(),
  onRemove: vi.fn(),
  regenerationDisabled: false,
  locked: false,
  ...overrides,
});

const openEditor = () => fireEvent.click(screen.getByRole("button", { name: "עריכת השורה" }));

describe("DraftClaimRow", () => {
  it("offers no way back before the text changes", () => {
    render(<DraftClaimRow actions={actions()} claim={claim} facts={facts} removal={{ route: "none" }} />);
    openEditor();
    expect(screen.queryByRole("button", { name: "שחזור הטקסט הקודם" })).not.toBeInTheDocument();
  });

  it("offers the previous wording once the typed text diverges, without raising an alert", () => {
    render(<DraftClaimRow actions={actions()} claim={claim} facts={facts} removal={{ route: "none" }} />);
    openEditor();
    fireEvent.change(screen.getByRole("textbox", { name: "טקסט השורה" }), { target: { value: "ניסוח חדש" } });
    expect(screen.getByRole("button", { name: "שחזור הטקסט הקודם" })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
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
    expect(screen.queryByRole("button", { name: "שחזור הטקסט הקודם" })).not.toBeInTheDocument();
  });

  it("offers to turn a line that links no fact into one, folded, and asks for no decision", () => {
    render(
      <DraftClaimRow
        actions={actions()}
        claim={{ ...claim, claim_type: "written", fact_ids: [], text: "ניסוח שכתבתי בעצמי." }}
        factResolution={<p>הפיכה לעובדה</p>}
        facts={[]}
        removal={{ route: "patch" }}
      />,
    );

    expect(screen.getByText("הפיכה לעובדה")).not.toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "נכתב ידנית" }));
    expect(screen.getByText("הפיכה לעובדה")).toBeVisible();
    // The AI words a line from its facts, and this one has none.
    expect(screen.queryByRole("button", { name: "יצירה מחדש של השורה" })).not.toBeInTheDocument();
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
