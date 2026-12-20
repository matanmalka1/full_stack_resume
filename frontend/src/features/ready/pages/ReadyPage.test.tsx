import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ApplicationDetail } from "@/api/contracts";
import { HASH, cvDocument, detail, json, operation, renderRoute } from "@/test/fixtures";
import { ReadyPage } from "./ReadyPage";

afterEach(() => {
  vi.unstubAllGlobals();
  Reflect.deleteProperty(navigator, "share");
  Reflect.deleteProperty(navigator, "canShare");
  sessionStorage.clear();
});

const readyDetail = (overrides: Partial<ApplicationDetail> = {}): ApplicationDetail =>
  detail({
    preparation_state: "ready",
    approved_at: "2026-08-25T08:00:00Z",
    available_actions: ["edit", "download_pdf"],
    recommended_action: "download_pdf",
    ...overrides,
  });

/* One answer per resource the screen reads. */
const refusal = (code: string) =>
  json({ type: `about:blank#${code.toLowerCase()}`, title: "Precondition Failed", status: 412, code, detail: "" }, 412);

/* `pdfRefusals`: the codes the PDF answers with, one per request, before it is served. */
const stubReads = (projection: ApplicationDetail, pdfRefusals: string[] = []) => {
  const refusals = [...pdfRefusals];
  const fetchMock = vi.fn((input: string | URL | Request) => {
    const url = String(input);
    if (url.includes("/document/pdf?") && refusals.length > 0) {
      return Promise.resolve(refusal(refusals.shift() ?? ""));
    }
    if (url.endsWith("/document/render")) {
      return Promise.resolve(json(operation(), 202, { Location: "/api/v1/operations/op-render" }));
    }
    if (url.endsWith("/operations/op-render")) {
      return Promise.resolve(json({ ...operation(), status: "succeeded", phase: "completed", is_terminal: true }));
    }
    if (url.endsWith("/document/decision-markdown")) {
      return Promise.resolve(json({ application_id: "app-1", document_id: "doc-1", markdown: "# Decision" }));
    }
    if (url.endsWith("/document/page-count")) {
      return Promise.resolve(json({ pages: 2, limit: 2 }));
    }
    if (url.includes("/document/pdf?")) {
      return Promise.resolve(
        new Response("%PDF-1.7", {
          headers: {
            "Content-Type": "application/pdf",
            "Content-Disposition": `attachment; filename="cv.pdf"; filename*=UTF-8''%D7%A7%D7%95%D7%A8%D7%95%D7%AA.pdf`,
          },
        }),
      );
    }
    if (url.endsWith("/document")) {
      return Promise.resolve(
        json(cvDocument({ preparation_state: projection.preparation_state, approved_at: projection.approved_at })),
      );
    }
    return Promise.resolve(json(projection));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
};

const renderReady = () => renderRoute("/applications/app-1/ready", "/applications/:applicationId/ready", <ReadyPage />);

describe("ReadyPage", () => {
  it("offers the Ready document's PDF and the way back to editing it", async () => {
    stubReads(readyDetail());
    renderReady();

    expect(await screen.findByRole("heading", { name: "קורות החיים מוכנים" })).toBeInTheDocument();
    /* The page itself, framed from the document's own preview. */
    expect(await screen.findByTitle("קורות החיים המוכנים")).toHaveAttribute(
      "src",
      `/api/v1/applications/app-1/document/preview?v=${HASH}`,
    );
    /* Once, beside the step's own command. */
    const downloads = await screen.findAllByRole("link", { name: "הורדת PDF" });
    expect(downloads).toHaveLength(1);
    expect(downloads[0]).toHaveAttribute("href", `/api/v1/applications/app-1/document/pdf?v=${HASH}`);
    /* Editing a Ready document is allowed; it is the way back, not a new record. */
    expect(screen.getByRole("link", { name: "עריכת קורות החיים" })).toHaveAttribute(
      "href",
      "/applications/app-1/draft",
    );
    expect(screen.queryByText("פרטים טכניים")).not.toBeInTheDocument();
    expect(screen.queryByText("חתימת המסמך")).not.toBeInTheDocument();
    /* The step ends with the way back to the CV library, opened on this CV. */
    expect(screen.getByRole("link", { name: "סיום" })).toHaveAttribute("href", "/?application=app-1");
  });

  it("sends a document that changed since rendering back to the editor, offering no file", async () => {
    stubReads(readyDetail({ preparation_state: "draft_in_progress", available_actions: ["edit"] }));
    renderReady();

    expect(await screen.findByRole("heading", { name: "קורות החיים אינם מוכנים כרגע" })).toBeInTheDocument();
    expect(screen.getByText("המסמך השתנה מאז שהופק")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "מעבר לעורך הטיוטה" })).toHaveAttribute(
      "href",
      "/applications/app-1/draft",
    );
    expect(screen.queryByRole("link", { name: "הורדת PDF" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "סיום" })).not.toBeInTheDocument();
  });

  it("on a phone, hands the PDF to the share sheet rather than following a link", async () => {
    /* A Home Screen app on iOS does nothing with a link to a download. */
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: true,
      media: query,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
    const share = vi.fn(() => Promise.resolve());
    Object.assign(navigator, { share, canShare: () => true });
    const fetchMock = stubReads(readyDetail());
    renderReady();

    const download = await screen.findByRole("link", { name: "הורדת PDF" });
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining("/document/pdf?"), expect.anything()),
    );
    /* The tap is taken only once the file is here; until then the link stands. */
    await waitFor(() => expect(fireEvent.click(download)).toBe(false));
    expect(share).toHaveBeenCalledTimes(1);
    const [file] = (share.mock.calls[0] as unknown as [{ files: File[] }])[0].files;
    expect(file.name).toBe("קורות.pdf");
    expect(file.type).toBe("application/pdf");
  });

  it("renders again a PDF the server's disk lost, then offers it", async () => {
    const fetchMock = stubReads(readyDetail(), ["ARTIFACT_PAYLOAD_MISSING"]);
    renderReady();

    /* While the worker makes the file again, the link waits rather than opening a refusal. */
    const preparing = await screen.findByRole("link", { name: "מכין את ה־PDF…" });
    expect(fireEvent.click(preparing)).toBe(false);
    const download = await screen.findByRole("link", { name: "הורדת PDF" });
    expect(download).toHaveAttribute("href", `/api/v1/applications/app-1/document/pdf?v=${HASH}`);
    const renders = fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/document/render"));
    expect(renders).toHaveLength(1);
    expect(screen.queryByText("לא ניתן להכין את קובץ ה־PDF")).not.toBeInTheDocument();
  });

  it("says a PDF refused for another reason on the screen, and renders nothing", async () => {
    const fetchMock = stubReads(readyDetail(), ["DOCUMENT_NOT_READY"]);
    renderReady();

    expect(await screen.findByText("לא ניתן להכין את קובץ ה־PDF")).toBeInTheDocument();
    expect(fireEvent.click(screen.getByRole("link", { name: "הורדת PDF" }))).toBe(false);
    expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith("/document/render"))).toBe(false);
  });
});
