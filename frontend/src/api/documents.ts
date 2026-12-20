import { type QueryClient, queryOptions } from "@tanstack/react-query";

import { invalidateApplicationViews } from "./applications";
import { ApiProblem, type ApiPath, apiRequest } from "./client";
import type {
  ApiSchemas,
  BuildFromAnalysisRequest,
  ClaimAddition,
  ClaimPatch,
  CreateDraftRequest,
  CVDocument,
  DecisionExport,
  DocumentActionRequest,
  DocumentCheck,
  DocumentMutation,
  DraftClaim,
  Operation,
  RegenerateDocumentClaimRequest,
  RegenerateDocumentSectionRequest,
  SetDocumentTemplateRequest,
  UpdateDocumentRequest,
} from "./contracts";
import { type QueuedOperation, queuedOperation } from "./operations";
import type { PreviewTemplate, TemplateName } from "./templates";

/* §3/§14-§16: the one CV document of an Application, and every command addressed to it.

   The document is mutable and there is exactly one per Application, so it is keyed by the
   Application rather than by an id of its own. `document_hash` is its concurrency token:
   the read returns it as the ETag, the autosave PATCH sends it back as `If-Match`, and
   every other command carries it in the body as `expected_document_hash` (§21) - an action
   on a resource is not a conditional replacement of it. */

/* The editable structure the read derives from `content`. Absent until content exists
   (`ready_to_draft`), which is why the editor narrows to it before drawing anything. */
export type DocumentOutline = NonNullable<CVDocument["outline"]>;

/* The document and the token that authorizes writing to it, kept together.

   A read that returned only the body would leave the ETag to be captured somewhere else,
   and the one thing an optimistic save must never do is send a token that came from a
   different read than the content the user was looking at. */
interface DocumentRead {
  document: CVDocument;
  etag: string | null;
}

export const documentQueryKey = (applicationId: string) => ["document", applicationId] as const;

const documentPath = (applicationId: string, suffix = ""): ApiPath =>
  `/api/v1/applications/${encodeURIComponent(applicationId)}/document${suffix}` as ApiPath;

/* `404` before the first analysis created the document, so callers enable this only
   once the projection names a `document_id`. */
export const documentQueryOptions = (applicationId: string) =>
  queryOptions({
    queryKey: documentQueryKey(applicationId),
    queryFn: async ({ signal }): Promise<DocumentRead> => {
      const response = await apiRequest<CVDocument>(documentPath(applicationId), { signal });
      return { document: response.data, etag: response.etag };
    },
  });

/* Every synchronous command that changes the document changes both its read and the §9
   projection that reports its state, so the two are refreshed together. The board is part
   of the Application views because it carries the same projection per row. */
export const invalidateDocumentViews = (queryClient: QueryClient, applicationId: string): Promise<unknown> =>
  Promise.all([
    queryClient.invalidateQueries({ queryKey: documentQueryKey(applicationId) }),
    invalidateApplicationViews(queryClient, applicationId),
  ]);

/* Every claim in the document, in reading order, headline and contacts included - the
   same set the backend walks, so the editor and the projection cannot disagree about what
   a claim is. */
export const outlineClaims = (outline: DocumentOutline): DraftClaim[] => [
  outline.headline,
  ...outline.contacts,
  ...outline.sections.flatMap((section) => section.claims),
];

/* The preview is framed, not fetched: the browser loads this URL inside a sandboxed
   iframe, so it never passes through `apiRequest` and never becomes a string this code
   holds. The hash is in the query string only so that a save produces a different URL and
   the frame reloads; the server ignores it and answers for the current document. */
export const documentPreviewSrc = (applicationId: string, documentHash: string): string =>
  `${documentPath(applicationId, "/preview")}?v=${encodeURIComponent(documentHash)}`;

/* The same preview in another template, without choosing it: the picker frames one per
   template so the user compares their own CV in each before changing anything. */
export const documentTemplatePreviewSrc = (
  applicationId: string,
  documentHash: string,
  template: PreviewTemplate,
): string =>
  `${documentPath(applicationId, "/preview")}?template=${encodeURIComponent(template)}&v=${encodeURIComponent(documentHash)}`;

/* Opened in a new tab rather than fetched, like the framed preview: the real PDF of the
   saved content, stamped as a draft and stored nowhere. The hash keeps a save from being
   answered by a cached older PDF. */
export const documentPreviewPdfHref = (applicationId: string, documentHash: string): string =>
  `${documentPath(applicationId, "/preview.pdf")}?v=${encodeURIComponent(documentHash)}`;

/* The rendered PDF of a Ready document (§16 `export_recruiter_pdf`). Opened, not fetched:
   the browser follows the link. The server computes the basis when it answers and refuses
   unless the document is Ready at that moment, so the link cannot hand over an outdated
   file even if the screen that drew it is. The hash in the query string only keeps a
   render from being answered by a cached earlier file; the server ignores it. */
export const documentPdfHref = (applicationId: string, documentHash: string): string =>
  `${documentPath(applicationId, "/pdf")}?v=${encodeURIComponent(documentHash)}`;

/* The same PDF as a file this code holds, for a phone. A link to a download is a dead end
   in an app opened from the Home Screen - iOS neither saves the file nor shows it - so a
   phone fetches the file ahead and hands it to the share sheet, whose "Save to Files" is
   the phone's download. Fetched before the tap, because the share sheet opens only within
   the tap's own moment and a fetch started by the tap outlasts it. Keyed by the hash: one
   Ready version is one file. */
const filenameFrom = (disposition: string | null): string => {
  const encoded = disposition?.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
  if (encoded !== undefined) {
    try {
      return decodeURIComponent(encoded);
    } catch {
      /* A malformed name falls through to the plain one. */
    }
  }
  return disposition?.match(/filename="([^"]+)"/i)?.[1] ?? "cv.pdf";
};

/* The refusal as the rest of the client carries it, so the screen words it from its code. */
const pdfProblem = async (response: Response): Promise<ApiProblem> => {
  const body: unknown = await response.json().catch(() => null);
  const named = typeof body === "object" && body !== null && "code" in body && typeof body.code === "string";
  return new ApiProblem({
    type: "about:blank#ready-pdf",
    title: "Ready PDF unavailable",
    status: response.status,
    code: named ? (body as { code: string }).code : "UNEXPECTED_HTTP_ERROR",
    detail: `HTTP ${response.status} for the Ready PDF`,
  });
};

export const documentPdfFileQueryOptions = (applicationId: string, documentHash: string) =>
  queryOptions({
    queryKey: ["document-pdf-file", applicationId, documentHash] as const,
    queryFn: async ({ signal }): Promise<File> => {
      const response = await fetch(documentPdfHref(applicationId, documentHash), {
        headers: { Accept: "application/pdf" },
        signal,
      });
      if (!response.ok) throw await pdfProblem(response);
      const blob = await response.blob();
      return new File([blob], filenameFrom(response.headers.get("Content-Disposition")), {
        type: "application/pdf",
      });
    },
    staleTime: Infinity,
    retry: false,
  });

export type DocumentPageCount = ApiSchemas["DocumentPageCountResponse"];

/* How many pages the saved content takes in its own template, and its Profile's limit.
   The server measures it with the browser the render uses, so each request costs a
   Chromium launch: it is keyed by the hash and never goes stale, so one saved version is
   measured once, and the caller asks only for a hash that has settled. `pages` is null
   when the server could not measure. */
export const documentPageCountQueryOptions = (applicationId: string, documentHash: string) =>
  queryOptions({
    queryKey: ["document-page-count", applicationId, documentHash] as const,
    queryFn: async ({ signal }): Promise<DocumentPageCount> =>
      (await apiRequest<DocumentPageCount>(documentPath(applicationId, "/page-count"), { signal })).data,
    staleTime: Infinity,
    retry: false,
  });

export interface DocumentPatch {
  claim_edits: ClaimPatch[];
  claim_removals: string[];
  claim_additions: ClaimAddition[];
  claim_orders?: Record<string, string[]>;
}

interface DocumentSave {
  mutation: DocumentMutation;
  etag: string | null;
}

/* §14 `update_document`, the autosave. The ETag is the caller's, and the caller's
   obligation is that it came from the read whose content the user was editing. The
   generated request type marks the defaulted lists required; the patch sends them all. */
export const updateDocument = async (
  applicationId: string,
  etag: string,
  patch: DocumentPatch,
): Promise<DocumentSave> => {
  const body: Omit<UpdateDocumentRequest, "claim_orders"> & Partial<Pick<UpdateDocumentRequest, "claim_orders">> =
    patch;
  const response = await apiRequest<DocumentMutation>(documentPath(applicationId), {
    method: "PATCH",
    body,
    etag,
  });
  return { mutation: response.data, etag: response.etag };
};

/* §14 `build_from_analysis`: synchronous. Re-pins the document to the named analysis with
   that analysis's deterministic selection and no content, and clears every stamp. The
   analysis is named by the caller - it is the one the screen offered - never resolved by
   the server. */
export const buildFromAnalysis = async (
  applicationId: string,
  expectedDocumentHash: string,
  analysisId: string,
): Promise<DocumentMutation> => {
  const body: BuildFromAnalysisRequest = { expected_document_hash: expectedDocumentHash, analysis_id: analysisId };
  const response = await apiRequest<DocumentMutation>(documentPath(applicationId, "/build-from-analysis"), {
    method: "POST",
    body,
  });
  return response.data;
};

/* Choose the template the CV renders with; `null` returns to the track's own. The
   template is part of the document hash, so an approved or Ready document returns to
   draft and the caller reads the document back for its new token. */
export const setDocumentTemplate = async (
  applicationId: string,
  expectedDocumentHash: string,
  template: TemplateName | null,
): Promise<DocumentMutation> => {
  const body: SetDocumentTemplateRequest = { expected_document_hash: expectedDocumentHash, template };
  const response = await apiRequest<DocumentMutation>(documentPath(applicationId, "/template"), {
    method: "POST",
    body,
  });
  return response.data;
};

/* §14 `create_draft`: asynchronous, and always an AI run. Activation writes content only
   while the document still carries the hash this call was addressed to. */
export const createDraft = async (
  applicationId: string,
  expectedDocumentHash: string,
  idempotencyKey: string,
): Promise<QueuedOperation> => {
  const body: CreateDraftRequest = {
    expected_document_hash: expectedDocumentHash,
    provider: "openai",
  };
  return queuedOperation(
    await apiRequest<Operation>(documentPath(applicationId, "/draft"), {
      method: "POST",
      body,
      idempotencyKey,
    }),
  );
};

/* §14 regeneration: an AI Operation over one exact document. An autosave that lands while
   the provider is answering changes the hash, so activation discards the result rather
   than overwriting the user's edit. `instruction` is omitted: the server defaults it. */
export const regenerateSection = async (
  document: CVDocument,
  section: string,
  idempotencyKey: string,
): Promise<QueuedOperation> => {
  const body: Omit<RegenerateDocumentSectionRequest, "instruction"> = {
    expected_document_hash: document.document_hash,
    section,
  };
  return queuedOperation(
    await apiRequest<Operation>(documentPath(document.application_id, "/regenerate-section"), {
      method: "POST",
      body,
      idempotencyKey,
    }),
  );
};

/* `keepText` reviews the user's own wording instead of writing new wording: the claim's
   current text goes to semantic review against its own facts (product spec §10). */
export const regenerateClaim = async (
  document: CVDocument,
  claimId: string,
  idempotencyKey: string,
  keepText = false,
): Promise<QueuedOperation> => {
  const body: Omit<RegenerateDocumentClaimRequest, "instruction"> = {
    expected_document_hash: document.document_hash,
    claim_id: claimId,
    keep_text: keepText,
  };
  return queuedOperation(
    await apiRequest<Operation>(documentPath(document.application_id, "/regenerate-claim"), {
      method: "POST",
      body,
      idempotencyKey,
    }),
  );
};

/* An AI reading of how the document's lines are written. Advice only: it changes nothing,
   and its findings arrive on the document read as `writing_review` once it succeeds -
   for exactly the hash it read, so an edit retires them. */
export const reviewWriting = async (document: CVDocument, idempotencyKey: string): Promise<QueuedOperation> => {
  const body: DocumentActionRequest = { expected_document_hash: document.document_hash };
  return queuedOperation(
    await apiRequest<Operation>(documentPath(document.application_id, "/review-writing"), {
      method: "POST",
      body,
      idempotencyKey,
    }),
  );
};

const documentAction = async <T>(applicationId: string, suffix: string, expectedDocumentHash: string): Promise<T> => {
  const body: DocumentActionRequest = { expected_document_hash: expectedDocumentHash };
  const response = await apiRequest<T>(documentPath(applicationId, suffix), { method: "POST", body });
  return response.data;
};

/* §15 `check_document`: synchronous deterministic validation. A failed check is `200`
   with `passed=false` - the report is data, not an exception. */
export const checkDocument = (applicationId: string, expectedDocumentHash: string): Promise<DocumentCheck> =>
  documentAction<DocumentCheck>(applicationId, "/check", expectedDocumentHash);

/* §15 `approve_document`: synchronous. It runs the same check and approves only when it
   passed; a failed check comes back as data, and a blocker as a `412` naming it. */
export const approveDocument = (applicationId: string, expectedDocumentHash: string): Promise<DocumentCheck> =>
  documentAction<DocumentCheck>(applicationId, "/approve", expectedDocumentHash);

/* §16 `render_document`: asynchronous. Admission requires the document to be approved;
   activation requires it to still carry the hash this call names. */
export const renderDocument = async (
  applicationId: string,
  expectedDocumentHash: string,
  idempotencyKey: string,
): Promise<QueuedOperation> => {
  const body: DocumentActionRequest = { expected_document_hash: expectedDocumentHash };
  return queuedOperation(
    await apiRequest<Operation>(documentPath(applicationId, "/render"), {
      method: "POST",
      body,
      idempotencyKey,
    }),
  );
};

/* §16 `export_decision_markdown`: the provenance export of the current document. Keyed by
   the hash, because it describes the document as it stands and a changed document is a
   different export. */
export const decisionExportQueryOptions = (applicationId: string, documentHash: string) =>
  queryOptions({
    queryKey: ["decision-export", applicationId, documentHash] as const,
    queryFn: async ({ signal }): Promise<DecisionExport> =>
      (await apiRequest<DecisionExport>(documentPath(applicationId, "/decision-markdown"), { signal })).data,
  });
