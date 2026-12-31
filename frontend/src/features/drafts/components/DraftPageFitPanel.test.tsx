import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PageFitReport } from "@/api/contracts";
import type { DocumentOutline } from "@/api/documents";
import { json } from "@/test/fixtures";
import { DraftPageFitPanel } from "./DraftPageFitPanel";

const claim = (id: string) => ({
  claim_id: id,
  style: "bullet" as const,
  text: `Line ${id}`,
  claim_type: "canonical" as const,
  fact_ids: [],
});

const outline = (...ids: string[]): DocumentOutline => ({
  headline: { ...claim("headline"), style: "headline", claim_type: "headline" },
  contacts: [],
  sections: [{ name: "Skills", claims: ids.map(claim) }],
});

const report = (overrides: Partial<PageFitReport> = {}): PageFitReport => ({
  code: "page_fit",
  status: "proposed",
  pages: 2,
  pages_after: 1,
  maximum: 1,
  proposed: ["a", "b"].map((id) => ({ claim_id: id, section: "Skills", text: `Line ${id}` })),
  trimmed: [],
  ...overrides,
});

const stubPages = (pages: number | null) =>
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(
        json({ application_id: "app-1", document_id: "doc-1", document_hash: "h1", template: null, pages, maximum: 1 }),
      ),
    ),
  );

const renderPanel = (props: Partial<Parameters<typeof DraftPageFitPanel>[0]> = {}) => {
  const onRemove = vi.fn();
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { gcTime: 0, retry: false } } })}>
      <DraftPageFitPanel
        applicationId="app-1"
        documentHash="h1"
        locked={false}
        onRemove={onRemove}
        outline={outline("a", "b", "c")}
        report={report()}
        {...props}
      />
    </QueryClientProvider>,
  );
  return onRemove;
};

afterEach(() => vi.unstubAllGlobals());

describe("DraftPageFitPanel", () => {
  it("offers the proposed lines already chosen, and removes only on the press", () => {
    stubPages(2);
    const onRemove = renderPanel();

    const lines = within(screen.getByRole("list", { name: "שורות שמוצע להסיר" }));
    expect(lines.getAllByRole("checkbox")).toHaveLength(2);
    lines.getAllByRole("checkbox").forEach((box) => expect(box).toBeChecked());
    expect(onRemove).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "הסרת 2 השורות שנבחרו" }));
    expect(onRemove).toHaveBeenCalledWith(["a", "b"]);
  });

  it("drops a proposed line that already left the draft", () => {
    stubPages(2);
    renderPanel({ outline: outline("b", "c") });
    expect(screen.queryByText("Line a")).not.toBeInTheDocument();
    expect(screen.getByText("Line b")).toBeInTheDocument();
  });

  it("cannot remove while the draft is locked or with nothing chosen", () => {
    stubPages(2);
    renderPanel({ locked: true });
    expect(screen.getByRole("button", { name: "הסרת 2 השורות שנבחרו" })).toBeDisabled();
  });

  it("goes when the reader ignores it, changing nothing", () => {
    stubPages(2);
    const onRemove = renderPanel();
    fireEvent.click(screen.getByRole("button", { name: "התעלמות מההצעה" }));
    expect(screen.queryByRole("region")).not.toBeInTheDocument();
    expect(onRemove).not.toHaveBeenCalled();
  });

  it("goes once the saved version fits, whichever lines made it fit", async () => {
    stubPages(1);
    renderPanel();
    await waitFor(() => expect(screen.queryByRole("region")).not.toBeInTheDocument());
  });

  it("says a draft is too long when there is nothing to propose", () => {
    stubPages(null);
    renderPanel({ report: report({ status: "over", pages: 3, pages_after: null, proposed: [] }) });
    expect(screen.getByRole("heading", { name: "הטיוטה תופסת 3 עמודים, והמגבלה היא עמוד אחד" })).toBeInTheDocument();
    expect(screen.getByText(/אין הצעה לשורות להסרה/)).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  });

  it("says when removing every proposed line is still not enough", () => {
    stubPages(3);
    renderPanel({ report: report({ status: "over", pages: 3, pages_after: 2 }) });
    expect(screen.getByText(/הסרתן לא תספיק/)).toBeInTheDocument();
  });
});
