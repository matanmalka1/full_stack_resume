import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { JOB_TEXT_MAX_BYTES } from "@/api/applications";
import type { DuplicateMatch } from "@/api/contracts";
import { settingsQueryKey } from "@/api/settings";
import { json } from "@/test/fixtures";
import { NewApplicationPage } from "./NewApplicationPage";

const problemResponse = (status: number, code: string, detail: string, context?: Record<string, unknown>): Response =>
  new Response(
    JSON.stringify({
      type: `about:blank#${code.toLowerCase()}`,
      title: "Precondition Failed",
      status,
      code,
      detail,
      ...(context === undefined ? {} : { context }),
    }),
    { status, headers: { "Content-Type": "application/problem+json" } },
  );

interface Call {
  path: string;
  body: unknown;
}

/* One stub for the intake and analysis endpoints, recording what each one was actually
   sent: the acknowledgement, exact job text, and analyzed job text hash are the contracts
   this screen has to keep. */
const stubFetch = (responses: Record<string, Response[]>) => {
  const calls: Call[] = [];
  const remaining = new Map(Object.entries(responses).map(([path, list]) => [path, [...list]]));

  const fetchMock = vi.fn((input: RequestInfo | URL, init: RequestInit = {}) => {
    const path = String(input);
    calls.push({
      path,
      body: typeof init.body === "string" ? JSON.parse(init.body) : undefined,
    });

    const next = remaining.get(path)?.shift();

    if (next === undefined) {
      throw new Error(`unexpected request to ${path}`);
    }

    return Promise.resolve(next);
  });

  vi.stubGlobal("fetch", fetchMock);

  return calls;
};

const match = (overrides: Partial<DuplicateMatch> = {}): DuplicateMatch => ({
  application_id: "app-existing",
  company: "Acme",
  target_role: "Backend Engineer",
  matched_on: ["company_title"],
  ...overrides,
});

const DUPLICATE_CHECK_PATH = "/api/v1/applications/duplicate-check";
const CREATE_PATH = "/api/v1/applications";
const ANALYSES_PATH = "/api/v1/applications/app-new/analyses";
const INTAKE_DRAFT_STORAGE_KEY = "cv-engine:application-intake-draft";

const storeIntakeDraft = (fields: { company: string; target_role: string; source_url: string; job_text: string }) => {
  window.localStorage.setItem(INTAKE_DRAFT_STORAGE_KEY, JSON.stringify({ fields, version: 1 }));
};

const queuedAnalysisResponse = (): Response =>
  json(
    {
      id: "op-analyze",
      application_id: "app-new",
      operation_type: "analyze_job",
      status: "queued",
      is_terminal: false,
      phase: "queued",
      message: "",
      created_at: "2026-08-31T07:00:00Z",
      outputs: [],
      available_actions: ["cancel"],
    },
    202,
    { Location: "/api/v1/operations/op-analyze" },
  );

const CreatedApplicationDestination = () => {
  const location = useLocation();
  const createdApplication = (
    location.state as {
      createdApplication?: { analysisProblem?: { detail?: unknown } | null; operationId?: unknown };
    } | null
  )?.createdApplication;
  const operationId = createdApplication?.operationId;

  return (
    <>
      <h1>פרטי משרה</h1>
      <p>{typeof operationId === "string" ? "הניתוח הופעל" : "הניתוח לא הופעל"}</p>
      {typeof createdApplication?.analysisProblem?.detail === "string" ? (
        <p>{createdApplication.analysisProblem.detail}</p>
      ) : null}
    </>
  );
};

const renderPage = (entry = "/", aiAvailable = false) => {
  const client = new QueryClient({
    defaultOptions: {
      /* The screen deliberately reads the Settings value already held by the shell.
         Keep that fixture alive for the test's duplicate-confirmation round trip; a
         zero-time cache can disappear between the two clicks and turn this into an
         unrelated Settings-fetch test. The client itself is discarded after each test. */
      queries: { retry: false, refetchInterval: false, gcTime: Infinity },
      mutations: { retry: false },
    },
  });
  client.setQueryData(settingsQueryKey, {
    settings: {
      default_ai_model: "gpt-5.6-terra",
      default_reasoning_effort: "medium",
      available_ai_models: [],
      provider_configured: aiAvailable,
    },
    etag: null,
  });

  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[entry]}>
        <Routes>
          <Route element={<NewApplicationPage />} path="/" />
          <Route element={<CreatedApplicationDestination />} path="/applications/:applicationId/analysis" />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
};

const fillIntake = (jobText = "Job description text") => {
  fireEvent.change(screen.getByLabelText("חברה"), { target: { value: " Acme " } });
  fireEvent.change(screen.getByLabelText("תפקיד"), {
    target: { value: "Backend Engineer" },
  });
  fireEvent.change(jobTextArea(), { target: { value: jobText } });
};

const jobTextArea = () => screen.getByRole("textbox", { name: /^טקסט המודעה/ });

/* Saving says whether it also analyzes: it does only where a provider can run one. */
const createButtonName = /^(שמירת המשרה|שמירה וניתוח המשרה)$/;

const submitForm = () => {
  fireEvent.click(screen.getByRole("button", { name: createButtonName }));
};

afterEach(() => {
  /* Unmount flushes the intake; clear storage only after that write completes. */
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.sessionStorage.clear();
  window.localStorage.clear();
});

describe("NewApplicationPage", () => {
  it("cancels back to the CV library", () => {
    renderPage("/");

    expect(screen.getByRole("link", { name: "ביטול" })).toHaveAttribute("href", "/");
    expect(screen.getByRole("heading", { name: "משרה חדשה" })).toBeInTheDocument();
  });

  it("promises an analysis only when a provider can run one", () => {
    renderPage("/");
    expect(screen.getByText(/ניתוח המשרה דורש ספק AI/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "שמירת המשרה" })).toBeInTheDocument();
    cleanup();

    renderPage("/", true);
    expect(screen.getByRole("button", { name: "שמירה וניתוח המשרה" })).toBeInTheDocument();
    expect(screen.queryByText(/ניתוח המשרה דורש ספק AI/)).not.toBeInTheDocument();
  });

  it("returns to the bare board when nothing was remembered", () => {
    renderPage("/");

    expect(screen.getByRole("link", { name: "ביטול" })).toHaveAttribute("href", "/");
  });

  it("restores an intake draft from persistent browser storage without changing its text", () => {
    storeIntakeDraft({
      company: " Acme Israel ",
      target_role: "Platform Engineer",
      source_url: "https://example.com/jobs/platform",
      job_text: "First line\n\nדרישות מורכבות — exactly as pasted.",
    });

    renderPage();

    expect(screen.getByText("הטיוטה שוחזרה מהדפדפן")).toBeInTheDocument();
    expect(screen.getByLabelText("חברה")).toHaveValue(" Acme Israel ");
    expect(screen.getByLabelText("תפקיד")).toHaveValue("Platform Engineer");
    expect(screen.getByLabelText("קישור למודעה (לא חובה)")).toHaveValue("https://example.com/jobs/platform");
    expect(jobTextArea()).toHaveValue("First line\n\nדרישות מורכבות — exactly as pasted.");
  });

  it("flushes the latest intake to persistent storage when the page unmounts before the debounce", () => {
    const view = renderPage();
    fillIntake("A long posting that must survive immediate navigation");

    view.unmount();

    const stored = JSON.parse(window.localStorage.getItem(INTAKE_DRAFT_STORAGE_KEY) ?? "null") as {
      fields?: { job_text?: string };
    } | null;
    expect(stored?.fields?.job_text).toBe("A long posting that must survive immediate navigation");

    window.sessionStorage.clear();
    renderPage();
    expect(jobTextArea()).toHaveValue("A long posting that must survive immediate navigation");
    expect(screen.getByLabelText("חברה")).toHaveValue(" Acme ");
  });

  it.each(["not valid JSON", "null", JSON.stringify({ version: 1, fields: { job_text: 42 } })])(
    "ignores malformed recovery data (%s) without breaking editing",
    (stored) => {
      window.localStorage.setItem(INTAKE_DRAFT_STORAGE_KEY, stored);
      renderPage();

      expect(jobTextArea()).toHaveValue("");
      fillIntake("A replacement intake");
      expect(jobTextArea()).toHaveValue("A replacement intake");
    },
  );

  it("reports a persistent-storage failure without losing input or blocking submission", async () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("Storage quota exceeded", "QuotaExceededError");
    });
    const calls = stubFetch({
      [DUPLICATE_CHECK_PATH]: [json({ matches: [match()] })],
    });
    renderPage();
    fillIntake("Keep this posting even when storage is full");

    expect(await screen.findByText("לא ניתן לשמור את הטיוטה בדפדפן - אין לסגור את העמוד")).toBeInTheDocument();
    expect(jobTextArea()).toHaveValue("Keep this posting even when storage is full");
    const closing = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(closing);
    expect(closing.defaultPrevented).toBe(true);

    submitForm();
    expect(await screen.findByText("נמצאה מועמדות דומה")).toBeInTheDocument();
    expect(calls[0].body).toMatchObject({ job_text: "Keep this posting even when storage is full" });
  });

  it("creates the application and queues its analysis when the precheck finds nothing", async () => {
    const calls = stubFetch({
      [DUPLICATE_CHECK_PATH]: [json({ matches: [] })],
      [CREATE_PATH]: [
        json(
          {
            application_id: "app-new",
            job_text_hash: "c".repeat(64),
            warnings: [],
            duplicate_matches: [],
          },
          201,
        ),
      ],
      [ANALYSES_PATH]: [queuedAnalysisResponse()],
    });
    renderPage("/", true);

    fillIntake();
    const createButton = screen.getByRole("button", { name: createButtonName });
    expect(createButton).toHaveAttribute("form", "application-intake-form");
    /* The command closes the form's own card, under the fields it submits. */
    expect(createButton.closest("form")).toHaveAttribute("id", "application-intake-form");
    submitForm();

    expect(await screen.findByRole("heading", { name: "פרטי משרה" })).toBeInTheDocument();
    expect(screen.getByText("הניתוח הופעל")).toBeInTheDocument();
    expect(calls).toEqual([
      {
        path: DUPLICATE_CHECK_PATH,
        body: {
          company: "Acme",
          target_role: "Backend Engineer",
          job_text: "Job description text",
          source_url: null,
        },
      },
      {
        path: CREATE_PATH,
        body: {
          company: "Acme",
          target_role: "Backend Engineer",
          job_text: "Job description text",
          source_url: null,
          acknowledged_duplicates: false,
        },
      },
      {
        path: ANALYSES_PATH,
        /* Analysis is AI-only, so the command names its provider unconditionally. */
        body: { job_text_hash: "c".repeat(64), provider: "openai" },
      },
    ]);
  });

  it("shows a spinner and an explicit label while checking for duplicates", async () => {
    let resolveCheck: (response: Response) => void = () => {};
    vi.stubGlobal(
      "fetch",
      vi.fn(
        () =>
          new Promise<Response>((resolve) => {
            resolveCheck = resolve;
          }),
      ),
    );
    renderPage();

    fillIntake();
    submitForm();

    const pendingButton = await screen.findByRole("button", { name: "בודק כפילויות…" });
    expect(pendingButton).toBeDisabled();
    expect(pendingButton).toHaveAttribute("aria-busy", "true");
    expect(pendingButton.querySelector("svg.animate-spin")).toHaveAttribute("aria-hidden", "true");

    resolveCheck(json({ matches: [match()] }));
    expect(await screen.findByText("נמצאה מועמדות דומה")).toBeInTheDocument();
  });

  it("offers the existing application and an explicit override instead of creating", async () => {
    const calls = stubFetch({
      [DUPLICATE_CHECK_PATH]: [json({ matches: [match({ matched_on: ["source_url", "company_title"] })] })],
    });
    renderPage();

    fillIntake();
    submitForm();

    expect(await screen.findByText("נמצאה מועמדות דומה")).toBeInTheDocument();
    const duplicateResult = screen.getByText("נמצאה מועמדות דומה. אפשר לפתוח אותה או לאשר יצירת מועמדות נוספת.");
    expect(duplicateResult.closest('[role="status"]')).not.toBeNull();
    expect(screen.getByText("אותה כתובת מקור · אותה חברה ואותו תפקיד")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "פתיחת המועמדות הקיימת: Acme — Backend Engineer" })).toHaveAttribute(
      "href",
      "/applications/app-existing/resume",
    );
    expect(
      screen.getByText("נדרש אישור מפורש כדי ליצור מועמדות נוספת. אפשר גם לפתוח אחת מהמועמדויות הקיימות."),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "יצירת מועמדות נוספת" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: createButtonName })).not.toBeInTheDocument();
    expect(screen.getByLabelText("חברה")).toHaveValue(" Acme ");
    expect(screen.getByLabelText("תפקיד")).toHaveValue("Backend Engineer");
    expect(jobTextArea()).toHaveValue("Job description text");
    expect(calls.map((call) => call.path)).toEqual([DUPLICATE_CHECK_PATH]);
  });

  /* Analysis is AI-only: with no provider it could only be queued to fail, so creation
     stops at the Application and the next screen says what is missing. */
  it("creates the application without queuing an analysis when no AI provider can run it", async () => {
    const calls = stubFetch({
      [DUPLICATE_CHECK_PATH]: [json({ matches: [] })],
      [CREATE_PATH]: [
        json({ application_id: "app-new", job_text_hash: "c".repeat(64), warnings: [], duplicate_matches: [] }, 201),
      ],
    });
    renderPage();

    fillIntake();
    submitForm();

    expect(await screen.findByRole("heading", { name: "פרטי משרה" })).toBeInTheDocument();
    expect(screen.getByText("הניתוח לא הופעל")).toBeInTheDocument();
    expect(calls.map((call) => call.path)).toEqual([DUPLICATE_CHECK_PATH, CREATE_PATH]);
  });

  it("creates anyway with an explicit acknowledgement and no second precheck", async () => {
    const calls = stubFetch({
      [DUPLICATE_CHECK_PATH]: [json({ matches: [match()] })],
      [CREATE_PATH]: [
        json(
          {
            application_id: "app-new",
            job_text_hash: "c".repeat(64),
            warnings: ["DUPLICATE_COMPANY_TITLE"],
            duplicate_matches: [match()],
          },
          201,
        ),
      ],
      [ANALYSES_PATH]: [queuedAnalysisResponse()],
    });
    renderPage("/", true);

    fillIntake();
    submitForm();

    fireEvent.click(await screen.findByRole("button", { name: "יצירת מועמדות נוספת" }));

    expect(await screen.findByRole("heading", { name: "פרטי משרה" })).toBeInTheDocument();
    expect(calls.map((call) => call.path)).toEqual([DUPLICATE_CHECK_PATH, CREATE_PATH, ANALYSES_PATH]);
    expect(calls[1].body).toMatchObject({ acknowledged_duplicates: true });
  });

  it("opens the created application when automatic analysis could not be queued", async () => {
    const calls = stubFetch({
      [DUPLICATE_CHECK_PATH]: [json({ matches: [] })],
      [CREATE_PATH]: [
        json(
          {
            application_id: "app-new",
            job_text_hash: "c".repeat(64),
            warnings: [],
            duplicate_matches: [],
          },
          201,
        ),
      ],
      [ANALYSES_PATH]: [problemResponse(503, "SERVICE_UNAVAILABLE", "analysis could not be queued")],
    });
    renderPage("/", true);

    fillIntake();
    submitForm();

    expect(await screen.findByRole("heading", { name: "פרטי משרה" })).toBeInTheDocument();
    expect(screen.getByText("הניתוח לא הופעל")).toBeInTheDocument();
    expect(screen.getByText(/analysis could not be queued/)).toBeInTheDocument();
    expect(window.localStorage.getItem(INTAKE_DRAFT_STORAGE_KEY)).toBeNull();
    expect(calls.map((call) => call.path)).toEqual([DUPLICATE_CHECK_PATH, CREATE_PATH, ANALYSES_PATH]);
  });

  it("presents the create command's own duplicate refusal as the same choice", async () => {
    stubFetch({
      [DUPLICATE_CHECK_PATH]: [json({ matches: [] })],
      [CREATE_PATH]: [
        problemResponse(
          412,
          "DUPLICATE_ACKNOWLEDGEMENT_REQUIRED",
          "possible duplicate applications require explicit acknowledgement",
          { matches: [match({ application_id: "app-raced" })] },
        ),
      ],
    });
    renderPage();

    fillIntake();
    submitForm();

    expect(await screen.findByText("נמצאה מועמדות דומה")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "פתיחת המועמדות הקיימת: Acme — Backend Engineer" })).toHaveAttribute(
      "href",
      "/applications/app-raced/resume",
    );
    expect(screen.queryByText("חסימה")).not.toBeInTheDocument();
  });

  /* The precheck is asynchronous and the form stays editable while it runs, so an answer
     can arrive describing text that is no longer on screen. Acting on it would send an
     acknowledgement for one posting together with the text of another. */
  it("does not apply a duplicate answer that arrives after the intake changed", async () => {
    let answer!: (response: Response) => void;
    const inFlight = new Promise<Response>((resolve) => {
      answer = resolve;
    });
    vi.stubGlobal(
      "fetch",
      vi.fn(() => inFlight),
    );

    renderPage();
    fillIntake();
    submitForm();

    fireEvent.change(jobTextArea(), {
      target: { value: "A completely different posting" },
    });
    answer(json({ matches: [match()] }));

    expect(await screen.findByText("הפרטים השתנו בזמן הבדיקה")).toBeInTheDocument();
    expect(screen.queryByText("נמצאה מועמדות דומה")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "יצירת מועמדות נוספת" })).not.toBeInTheDocument();
  });

  it("does not create from a zero-match check after the intake changed", async () => {
    let answer!: (response: Response) => void;
    const fetchMock = vi.fn(
      () =>
        new Promise<Response>((resolve) => {
          answer = resolve;
        }),
    );
    vi.stubGlobal("fetch", fetchMock);
    renderPage();
    fillIntake();
    submitForm();

    /* handleSubmit validates asynchronously; edit only after the old intake has
       actually been sent and the deferred response's resolver exists. */
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    fireEvent.change(jobTextArea(), { target: { value: "The posting now on screen" } });
    answer(json({ matches: [] }));

    expect(await screen.findByText("הפרטים השתנו בזמן הבדיקה")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(jobTextArea()).toHaveValue("The posting now on screen");
  });

  it("clears the stale-answer notice once the intake is edited again", async () => {
    let answer!: (response: Response) => void;
    const inFlight = new Promise<Response>((resolve) => {
      answer = resolve;
    });
    vi.stubGlobal(
      "fetch",
      vi.fn(() => inFlight),
    );

    renderPage();
    fillIntake();
    submitForm();

    fireEvent.change(jobTextArea(), { target: { value: "Second text" } });
    answer(json({ matches: [match()] }));

    expect(await screen.findByText("הפרטים השתנו בזמן הבדיקה")).toBeInTheDocument();

    fireEvent.change(jobTextArea(), { target: { value: "Third text" } });

    await waitFor(() => {
      expect(screen.queryByText("הפרטים השתנו בזמן הבדיקה")).not.toBeInTheDocument();
    });
  });

  it("withdraws the duplicate choice when the intake is edited", async () => {
    stubFetch({
      [DUPLICATE_CHECK_PATH]: [json({ matches: [match()] })],
    });
    renderPage();

    fillIntake();
    submitForm();

    expect(await screen.findByText("נמצאה מועמדות דומה")).toBeInTheDocument();

    fireEvent.change(jobTextArea(), {
      target: { value: "A different posting" },
    });

    await waitFor(() => {
      expect(screen.queryByText("נמצאה מועמדות דומה")).not.toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: "יצירת מועמדות נוספת" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: createButtonName })).toBeInTheDocument();
  });

  it("shows a refused creation as a blocker in this screen's words, not the server's", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    stubFetch({
      [DUPLICATE_CHECK_PATH]: [json({ matches: [] })],
      /* A code this client's table does not translate, so the fallback path is what is
         under test. */
      [CREATE_PATH]: [problemResponse(412, "UNRECOGNIZED_REFUSAL", "job text is required")],
    });
    renderPage();

    fillIntake();
    submitForm();

    expect(await screen.findByText("המועמדות לא נוצרה")).toBeInTheDocument();
    expect(screen.getByText("חסימה")).toBeInTheDocument();
    expect(screen.getByText("הפרטים שהוזנו נשארו בטופס. אפשר לנסות שוב.")).toBeInTheDocument();
    /* The server's detail and code are English diagnostics: they go to the console, and
       neither reaches the page. */
    expect(screen.queryByText(/job text is required|UNRECOGNIZED_REFUSAL/)).toBeNull();
    expect(warn).toHaveBeenCalledWith(
      "ui_error",
      expect.objectContaining({ code: "UNRECOGNIZED_REFUSAL", detail: "job text is required" }),
    );
    warn.mockRestore();
  });

  it("maps server validation locations to fields and preserves every entered value", async () => {
    stubFetch({
      [DUPLICATE_CHECK_PATH]: [
        problemResponse(422, "REQUEST_VALIDATION_FAILED", "The request did not match the API contract.", {
          issues: [
            { location: ["body", "company"], type: "string_too_long" },
            { location: ["body", "source_url"], type: "string_too_long" },
            { location: ["body", "job_text"], type: "string_type" },
          ],
        }),
      ],
    });
    renderPage();
    const pastedText = "Line one\n\nשורה שנייה עם סימנים — keep me";

    fillIntake(pastedText);
    fireEvent.change(screen.getByLabelText("קישור למודעה (לא חובה)"), {
      target: { value: "https://example.com/jobs/keep-this-value" },
    });
    submitForm();

    expect(await screen.findByText(/יש לתקן את השדות המסומנים/)).toBeInTheDocument();
    expect(screen.getByLabelText("חברה")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("קישור למודעה (לא חובה)")).toHaveAttribute("aria-invalid", "true");
    expect(jobTextArea()).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("תפקיד")).not.toHaveAttribute("aria-invalid");
    expect(screen.getByLabelText("חברה")).toHaveValue(" Acme ");
    expect(screen.getByLabelText("תפקיד")).toHaveValue("Backend Engineer");
    expect(screen.getByLabelText("קישור למודעה (לא חובה)")).toHaveValue("https://example.com/jobs/keep-this-value");
    expect(jobTextArea()).toHaveValue(pastedText);

    await waitFor(() => {
      expect(JSON.parse(window.localStorage.getItem(INTAKE_DRAFT_STORAGE_KEY) ?? "null")).toMatchObject({
        fields: {
          company: " Acme ",
          target_role: "Backend Engineer",
          source_url: "https://example.com/jobs/keep-this-value",
          job_text: pastedText,
        },
      });
    });
  });

  /* The same rule the Job Detail posting update applies (applicationInput.validateSourceUrl),
     which mirrors the server's own pattern: a malformed address is refused under its field
     before anything is sent, and editing it to a valid one clears the refusal. */
  it("refuses a malformed source URL under its field before sending anything", async () => {
    const calls = stubFetch({});
    renderPage();
    fillIntake();
    fireEvent.change(screen.getByLabelText("קישור למודעה (לא חובה)"), { target: { value: "ftp://example.com/job" } });

    submitForm();

    expect(await screen.findByText("הכתובת חייבת להתחיל ב-http:// או https:// וללא רווחים.")).toBeInTheDocument();
    expect(calls).toEqual([]);
    expect(screen.getByLabelText("קישור למודעה (לא חובה)")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("קישור למודעה (לא חובה)")).toHaveValue("ftp://example.com/job");
    expect(jobTextArea()).toHaveValue("Job description text");

    fireEvent.change(screen.getByLabelText("קישור למודעה (לא חובה)"), { target: { value: "https://example.com/job" } });
    await waitFor(() => expect(screen.getByLabelText("קישור למודעה (לא חובה)")).not.toHaveAttribute("aria-invalid"));
    expect(jobTextArea()).toHaveValue("Job description text");
  });

  it("removes the recovery draft only after application creation succeeds", async () => {
    storeIntakeDraft({
      company: "Acme",
      target_role: "Backend Engineer",
      source_url: "",
      job_text: "Job description text",
    });
    stubFetch({
      [DUPLICATE_CHECK_PATH]: [json({ matches: [] })],
      [CREATE_PATH]: [
        json(
          {
            application_id: "app-new",
            job_text_hash: "c".repeat(64),
            warnings: [],
            duplicate_matches: [],
          },
          201,
        ),
      ],
      [ANALYSES_PATH]: [queuedAnalysisResponse()],
    });
    renderPage();

    submitForm();

    expect(await screen.findByRole("heading", { name: "פרטי משרה" })).toBeInTheDocument();
    expect(window.localStorage.getItem(INTAKE_DRAFT_STORAGE_KEY)).toBeNull();
  });

  it("keeps newer text as a recovery draft when an older acknowledged creation finishes", async () => {
    let finishCreation!: (response: Response) => void;
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const path = String(input);
      if (path === DUPLICATE_CHECK_PATH) return Promise.resolve(json({ matches: [match()] }));
      if (path === CREATE_PATH) {
        return new Promise<Response>((resolve) => {
          finishCreation = resolve;
        });
      }
      if (path === ANALYSES_PATH) return Promise.resolve(queuedAnalysisResponse());
      throw new Error(`unexpected request to ${path}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    renderPage();
    fillIntake("The posting submitted for creation");
    submitForm();
    fireEvent.click(await screen.findByRole("button", { name: "יצירת מועמדות נוספת" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));

    fireEvent.change(jobTextArea(), { target: { value: "Newer unsent posting" } });
    finishCreation(
      json(
        {
          application_id: "app-new",
          job_text_hash: "c".repeat(64),
          warnings: ["DUPLICATE_COMPANY_TITLE"],
          duplicate_matches: [match()],
        },
        201,
      ),
    );

    expect(await screen.findByRole("heading", { name: "פרטי משרה" })).toBeInTheDocument();
    const stored = JSON.parse(window.localStorage.getItem(INTAKE_DRAFT_STORAGE_KEY) ?? "null") as {
      fields?: { job_text?: string };
    } | null;
    expect(stored?.fields?.job_text).toBe("Newer unsent posting");
  });

  it("refuses to submit an empty form and never calls the API", async () => {
    const calls = stubFetch({});
    renderPage();

    submitForm();

    expect(await screen.findByText("יש להזין את שם החברה.")).toBeInTheDocument();
    expect(screen.getByText("יש להזין את תפקיד היעד.")).toBeInTheDocument();
    expect(screen.getByText("יש להזין את טקסט המשרה.")).toBeInTheDocument();
    expect(calls).toEqual([]);
  });

  it("blocks creation when the job text exceeds the server byte budget", () => {
    const calls = stubFetch({});
    renderPage();
    const overBudgetText = "a".repeat(JOB_TEXT_MAX_BYTES + 1);

    fillIntake(overBudgetText);

    expect(screen.getByText("— חורג מהגודל המותר")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: createButtonName })).toBeDisabled();
    expect(calls).toEqual([]);
  });

  describe("filling the form from a posting's link", () => {
    const IMPORT_PATH = "/api/v1/applications/posting-import";
    const linkField = () => screen.getByLabelText("קישור למודעה (לא חובה)");
    const importButton = () => screen.getByRole("button", { name: "מילוי מהקישור" });
    const pasteLink = (url: string) => {
      fireEvent.paste(linkField(), { clipboardData: { getData: () => url } });
      fireEvent.change(linkField(), { target: { value: url } });
    };
    const imported = (overrides: Record<string, unknown> = {}) =>
      json({
        source_url: "https://www.linkedin.com/jobs/view/4498146916/",
        company: "Comblack",
        target_role: "Python Developer",
        job_text: "COMBLACK is hiring a Python Developer.\n\n- 3 years of Python",
        source: "linkedin",
        ...overrides,
      });

    it("reads a pasted link and fills every empty field, keeping the canonical link", async () => {
      const calls = stubFetch({ [IMPORT_PATH]: [imported()] });
      renderPage();

      pasteLink("https://www.linkedin.com/jobs/search/?currentJobId=4498146916");

      expect(await screen.findByText(/מולאו מהמודעה: החברה, התפקיד וטקסט המודעה/)).toBeInTheDocument();
      expect(calls).toEqual([
        { path: IMPORT_PATH, body: { url: "https://www.linkedin.com/jobs/search/?currentJobId=4498146916" } },
      ]);
      expect(screen.getByLabelText("חברה")).toHaveValue("Comblack");
      expect(screen.getByLabelText("תפקיד")).toHaveValue("Python Developer");
      expect(jobTextArea()).toHaveValue("COMBLACK is hiring a Python Developer.\n\n- 3 years of Python");
      expect(linkField()).toHaveValue("https://www.linkedin.com/jobs/view/4498146916/");
      await waitFor(() => {
        expect(JSON.parse(window.localStorage.getItem(INTAKE_DRAFT_STORAGE_KEY) ?? "null")).toMatchObject({
          fields: { company: "Comblack", source_url: "https://www.linkedin.com/jobs/view/4498146916/" },
        });
      });
    });

    it("never replaces what the user already entered, and says what it kept", async () => {
      stubFetch({ [IMPORT_PATH]: [imported()] });
      renderPage();
      fireEvent.change(screen.getByLabelText("חברה"), { target: { value: "My own name" } });
      fireEvent.change(jobTextArea(), { target: { value: "My own pasted text" } });

      pasteLink("https://jobs.example/1");

      expect(await screen.findByText(/מולאו מהמודעה: התפקיד/)).toBeInTheDocument();
      expect(screen.getByText(/החברה וטקסט המודעה לא הוחלפו/)).toBeInTheDocument();
      expect(screen.getByLabelText("חברה")).toHaveValue("My own name");
      expect(screen.getByLabelText("תפקיד")).toHaveValue("Python Developer");
      expect(jobTextArea()).toHaveValue("My own pasted text");
    });

    it("asks for what the page did not name", async () => {
      stubFetch({ [IMPORT_PATH]: [imported({ company: "", source: "page_text" })] });
      renderPage();

      pasteLink("https://jobs.example/2");

      expect(await screen.findByText(/לא נמצאו בדף: החברה. יש להשלים ידנית/)).toBeInTheDocument();
      expect(screen.getByText(/הטקסט נלקח מהדף כולו/)).toBeInTheDocument();
      expect(screen.getByLabelText("חברה")).toHaveValue("");
    });

    it("explains a refusal by its reason and leaves the form as it was", async () => {
      stubFetch({
        [IMPORT_PATH]: [
          problemResponse(422, "JOB_POSTING_IMPORT_FAILED", "the site refused to serve the page", {
            reason: "refused",
          }),
        ],
      });
      renderPage();

      pasteLink("https://www.linkedin.com/jobs/view/1234567");

      expect(await screen.findByText(/האתר לא מאפשר לקרוא את המודעה מכאן/)).toBeInTheDocument();
      expect(jobTextArea()).toHaveValue("");
      expect(linkField()).toHaveValue("https://www.linkedin.com/jobs/view/1234567");
    });

    it("falls back to a general message when the failure names no reason", async () => {
      stubFetch({ [IMPORT_PATH]: [problemResponse(500, "INTERNAL", "An internal dependency failed.")] });
      renderPage();

      pasteLink("https://jobs.example/3");

      expect(await screen.findByText(/לא הצלחנו לקרוא את המודעה מהקישור/)).toBeInTheDocument();
    });

    it("does not read pasted text that is not a link, or a paste into part of a link", () => {
      const calls = stubFetch({});
      renderPage();

      fireEvent.paste(linkField(), { clipboardData: { getData: () => "not a link" } });
      fireEvent.change(linkField(), { target: { value: "https://jobs.example/" } });
      const input = linkField() as HTMLInputElement;
      input.setSelectionRange(input.value.length, input.value.length);
      fireEvent.paste(input, { clipboardData: { getData: () => "https://other.example/" } });

      expect(calls).toEqual([]);
    });

    it("reads a typed link from the press, which waits for a valid address", async () => {
      const calls = stubFetch({ [IMPORT_PATH]: [imported()] });
      renderPage();

      expect(importButton()).toBeDisabled();
      fireEvent.change(linkField(), { target: { value: "jobs.example/4" } });
      expect(importButton()).toBeDisabled();
      fireEvent.change(linkField(), { target: { value: "  https://jobs.example/4 " } });
      fireEvent.click(importButton());

      expect(await screen.findByText(/מולאו מהמודעה/)).toBeInTheDocument();
      expect(calls).toEqual([{ path: IMPORT_PATH, body: { url: "https://jobs.example/4" } }]);
    });

    it("drops the answer to a link the user has since replaced", async () => {
      let answerFirst: (response: Response) => void = () => undefined;
      const first = new Promise<Response>((resolve) => {
        answerFirst = resolve;
      });
      const fetchMock = vi
        .fn()
        .mockImplementationOnce((_input: RequestInfo | URL, init: RequestInit = {}) => {
          init.signal?.addEventListener("abort", () => answerFirst(imported({ company: "Stale Co" })));
          return first;
        })
        .mockImplementationOnce(() => Promise.resolve(imported({ company: "Fresh Co" })));
      vi.stubGlobal("fetch", fetchMock);
      renderPage();

      pasteLink("https://jobs.example/old");
      fireEvent.change(linkField(), { target: { value: "" } });
      pasteLink("https://jobs.example/new");

      expect(await screen.findByText(/מולאו מהמודעה/)).toBeInTheDocument();
      expect(screen.getByLabelText("חברה")).toHaveValue("Fresh Co");
    });
  });

  describe("a posting shared from another app", () => {
    const IMPORT_PATH = "/api/v1/applications/posting-import";
    const linkField = () => screen.getByLabelText("קישור למודעה (לא חובה)");
    const imported = () =>
      json({
        source_url: "https://www.linkedin.com/jobs/view/4498146916/",
        company: "Comblack",
        target_role: "Python Developer",
        job_text: "COMBLACK is hiring a Python Developer.",
        source: "linkedin",
      });
    const shareEntry = (params: Record<string, string>) => `/?${new URLSearchParams(params).toString()}`;

    it("reads a link shared inside text and leaves the share out of the address", async () => {
      const calls = stubFetch({ [IMPORT_PATH]: [imported()] });
      renderPage(shareEntry({ text: "Check out this job: https://www.linkedin.com/jobs/view/4498146916" }));

      expect(await screen.findByText(/מולאו מהמודעה: החברה, התפקיד וטקסט המודעה/)).toBeInTheDocument();
      expect(calls.map((call) => call.body)).toContainEqual({ url: "https://www.linkedin.com/jobs/view/4498146916" });
      expect(screen.getByLabelText("חברה")).toHaveValue("Comblack");
      expect(linkField()).toHaveValue("https://www.linkedin.com/jobs/view/4498146916/");
    });

    it("puts a shared posting text, with no link, into the posting field", async () => {
      const calls = stubFetch({});
      const posting =
        "Senior Data Engineer. We need five years of Spark, Airflow and SQL, and a love of clean pipelines.";
      renderPage(shareEntry({ text: posting }));

      expect(await screen.findByRole("textbox", { name: /^טקסט המודעה/ })).toHaveValue(posting);
      expect(calls).toEqual([]);
    });

    it("starts the shared job on a clean form and lets the displaced draft be restored", async () => {
      storeIntakeDraft({
        company: "Old Co",
        target_role: "Old Role",
        source_url: "https://jobs.example/old",
        job_text: "Old posting",
      });
      stubFetch({ [IMPORT_PATH]: [imported()] });
      renderPage(shareEntry({ url: "https://www.linkedin.com/jobs/view/4498146916" }));

      expect(await screen.findByText(/מולאו מהמודעה/)).toBeInTheDocument();
      expect(screen.getByText("המשרה ששותפה החליפה טיוטה קודמת")).toBeInTheDocument();
      expect(screen.getByText(/Old Role · Old Co/)).toBeInTheDocument();
      expect(screen.getByLabelText("חברה")).toHaveValue("Comblack");

      fireEvent.click(screen.getByRole("button", { name: "שחזור הטיוטה הקודמת" }));

      expect(screen.getByLabelText("חברה")).toHaveValue("Old Co");
      expect(jobTextArea()).toHaveValue("Old posting");
      expect(linkField()).toHaveValue("https://jobs.example/old");
      expect(screen.queryByText("המשרה ששותפה החליפה טיוטה קודמת")).not.toBeInTheDocument();
      expect(screen.queryByText(/מולאו מהמודעה/)).not.toBeInTheDocument();
    });

    it("keeps the draft of the same job when that job is shared again", async () => {
      storeIntakeDraft({
        company: "Comblack",
        target_role: "",
        source_url: "https://www.linkedin.com/jobs/view/4498146916/",
        job_text: "",
      });
      stubFetch({ [IMPORT_PATH]: [imported()] });
      renderPage(shareEntry({ url: "https://www.linkedin.com/jobs/view/4498146916" }));

      expect(await screen.findByText(/מולאו מהמודעה: התפקיד וטקסט המודעה/)).toBeInTheDocument();
      expect(screen.queryByText("המשרה ששותפה החליפה טיוטה קודמת")).not.toBeInTheDocument();
      expect(screen.queryByText(/לא נמצאו בדף/)).not.toBeInTheDocument();
    });

    it("says the form already matches when the same posting is read again", async () => {
      storeIntakeDraft({
        company: "Comblack",
        target_role: "Python Developer",
        source_url: "https://www.linkedin.com/jobs/view/4498146916/",
        job_text: "COMBLACK is hiring a Python Developer.",
      });
      stubFetch({ [IMPORT_PATH]: [imported()] });
      renderPage(shareEntry({ url: "https://www.linkedin.com/jobs/view/4498146916" }));

      expect(await screen.findByText("הפרטים בטופס כבר תואמים את המודעה.")).toBeInTheDocument();
      expect(screen.queryByText(/לא נמצאו בדף|לא הוחלפו/)).not.toBeInTheDocument();
    });

    it("says when nothing shared could be used", () => {
      stubFetch({});
      renderPage(shareEntry({ title: "Acme", text: "look at this" }));

      expect(screen.getByText("לא נמצא קישור במה ששותף")).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "הבנתי" }));
      expect(screen.queryByText("לא נמצא קישור במה ששותף")).not.toBeInTheDocument();
    });
  });
});
