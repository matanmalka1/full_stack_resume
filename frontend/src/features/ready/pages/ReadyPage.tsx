import { useQuery } from "@tanstack/react-query";
import { BookOpen, Check, ChevronRight, CircleHelp, Download, PencilLine } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { watchedApplicationDetailQueryOptions } from "@/api/applications";
import {
  decisionExportQueryOptions,
  documentPdfFileQueryOptions,
  documentPdfHref,
  documentPreviewSrc,
  documentQueryOptions,
} from "@/api/documents";
import { routePaths } from "@/navigation/routePaths";
import { useRequiredParam } from "@/navigation/useRequiredParam";
import { ApplicationRecordMenu, PreparationAlerts, WorkflowStageRail } from "@/features/preparation";
import { TemplateSwitcher } from "@/features/templates";
import { buttonClasses } from "@/ui/Button";
import { Callout } from "@/ui/Callout";
import { CommitBar } from "@/ui/CommitBar";
import { Dialog } from "@/ui/Dialog";
import { DocumentFrame } from "@/ui/DocumentFrame";
import { ErrorCallout } from "@/ui/ErrorCallout";
import { ListCard, ListRow } from "@/ui/ListCard";
import { LiveRegion } from "@/ui/LiveRegion";
import { PageHeading } from "@/ui/PageHeading";
import { QueryState } from "@/ui/QueryState";
import { Skeleton } from "@/ui/Skeleton";
import { useIsPhone } from "@/ui/useIsPhone";
import { DecisionDocument } from "../components/DecisionDocument";

const readyLoading = (
  <div className="flex flex-col gap-4">
    <LiveRegion>טוען את קורות החיים המוכנים…</LiveRegion>
    <Skeleton className="block h-24 w-full" />
    <Skeleton className="block h-48 w-full" />
  </div>
);

const downloadBlob = (blob: Blob, filename: string) => {
  const href = URL.createObjectURL(blob);
  const anchor = window.document.createElement("a");
  anchor.href = href;
  anchor.download = filename;
  /* Firefox ignores a click on a detached anchor, and revoking the URL in the same task
     can cancel the download before the browser has read the blob. */
  anchor.hidden = true;
  window.document.body.append(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(href), 0);
};

const downloadMarkdown = (markdown: string, filename: string) =>
  downloadBlob(new Blob([markdown], { type: "text/markdown;charset=utf-8" }), filename);

/* Whether this browser can hand a file to the system's share sheet at all. */
const canShareFiles = (): boolean => typeof navigator.share === "function" && typeof navigator.canShare === "function";

/* The ready step: the Application's one document, once the projection says it is Ready.

   Ready is a state of the document, not a record of its own (§5): it holds exactly while
   the rendered files, the approval and the current basis agree. So this screen reads the
   state rather than deciding it, and the editor is always one press away - editing a
   Ready document is allowed and simply returns it to draft.

   Drawn as the design draws it, without the wizard's stage bar: the finished page at the
   start of a wide screen, and beside it the statement, the file's facts, the two things
   done with it, and the ways into how it was made. On a phone the page stands under the
   statement at the screen's width and the two commands pin to the screen's bottom edge.

   The page is the document itself, framed as the editor frames it: Ready holds only
   while the content matches the rendered files, so the preview of the current content
   is the page the PDF carries. */
export const ReadyPage = () => {
  const applicationId = useRequiredParam("applicationId");
  const isPhone = useIsPhone();
  const [downloadStarted, setDownloadStarted] = useState(false);
  const [decisionOpen, setDecisionOpen] = useState(false);
  const [factsOpen, setFactsOpen] = useState(false);

  const applicationQuery = useQuery(watchedApplicationDetailQueryOptions(applicationId));
  const detail = applicationQuery.data;
  const ready = detail?.preparation_state === "ready";
  const navigate = useNavigate();
  /* A new template leaves the content approved but its PDF behind, so the reader goes on
     to the editor, where the PDF is made again. */
  const templateSwitcher = (
    <TemplateSwitcher
      applicationId={applicationId}
      detail={detail}
      onApplied={() => void navigate(routePaths.draft(applicationId))}
    />
  );
  const documentHash = detail?.document_hash ?? null;
  const documentQuery = useQuery({
    ...documentQueryOptions(applicationId),
    enabled: detail?.document_id != null,
  });
  const decisionQuery = useQuery({
    ...decisionExportQueryOptions(applicationId, documentHash ?? ""),
    enabled: ready && documentHash !== null,
  });
  const document = documentQuery.data?.document;
  /* A fact is listed by its own words; one the read carries without them has nothing
     to show the reader but an identifier, so it is left out. */
  const chosenFacts = (document?.facts ?? []).filter((fact) => fact.text != null && fact.text.trim() !== "");

  const canDownload = ready && documentHash !== null;
  /* On a phone the PDF is fetched ahead and shared as a file (see `documentPdfFileQueryOptions`).
     There the link is never followed: in an app opened from the Home Screen a refusal
     would open as a bare page with no way back. A tap before the file arrives waits for
     it, and a refusal is said on this screen. Where sharing a file is not offered, the
     link works as it does on a wide screen. */
  const sharePdf = isPhone && canShareFiles();
  const pdfFileQuery = useQuery({
    ...documentPdfFileQueryOptions(applicationId, documentHash ?? ""),
    enabled: sharePdf && canDownload,
  });
  const pdfFile = sharePdf ? pdfFileQuery.data : undefined;
  const pdfPreparing = sharePdf && canDownload && pdfFileQuery.isPending;
  const [pdfErrorShown, setPdfErrorShown] = useState(false);
  const pdfError = sharePdf && pdfErrorShown ? pdfFileQuery.error : null;

  if (applicationQuery.error !== null) {
    /* A failed read owns the whole route surface, including its 404 frame. */
    return (
      <QueryState
        error={applicationQuery.error}
        errorTitle="לא ניתן לטעון את קורות החיים המוכנים"
        onRetry={() => void applicationQuery.refetch()}
      />
    );
  }

  const role = detail?.application.target_role;

  /* Download is the step's command; the way back to the board stands beside it. */
  const downloadButton =
    !canDownload || documentHash === null ? null : (
      <a
        className={buttonClasses("primary", "w-full shadow-action", isPhone ? "large" : "default")}
        href={documentPdfHref(applicationId, documentHash)}
        key="download-pdf"
        aria-busy={pdfPreparing || undefined}
        onClick={(event) => {
          if (sharePdf && pdfFile === undefined) {
            event.preventDefault();
            if (pdfFileQuery.isError) {
              setPdfErrorShown(true);
              void pdfFileQuery.refetch();
            }
            return;
          }
          setDownloadStarted(true);
          if (pdfFile === undefined || !navigator.canShare({ files: [pdfFile] })) return;
          event.preventDefault();
          navigator.share({ files: [pdfFile] }).catch((error: unknown) => {
            /* Closing the sheet is the reader's choice, not a failure. */
            if (error instanceof DOMException && error.name === "AbortError") return;
            downloadBlob(pdfFile, pdfFile.name);
          });
        }}
      >
        <Download aria-hidden="true" className="size-icon-lg" />
        {pdfPreparing ? "מכין את ה־PDF…" : downloadStarted ? "הורדת PDF שוב" : "הורדת PDF"}
      </a>
    );

  /* One frame, placed by width: drawing it in both places and hiding one would load the
     document twice. */
  const page =
    !ready || documentHash === null ? null : (
      <DocumentFrame
        className={isPhone ? "w-full" : "max-w-130 flex-1"}
        src={documentPreviewSrc(applicationId, documentHash)}
        title="קורות החיים המוכנים"
      />
    );

  const finish = !ready ? null : (
    <Link
      className={buttonClasses("secondary", "w-full", isPhone ? "large" : "default")}
      to={routePaths.home(applicationId)}
    >
      <Check aria-hidden="true" className="size-icon-lg" />
      סיום
    </Link>
  );

  const statement = !ready
    ? "קורות החיים יחזרו להיות מוכנים לאחר בדיקה, אישור ויצירת הקבצים מחדש בעורך."
    : "הורידו את הקובץ ומסרו אותו למגייס.";

  const heading = detail !== undefined && !ready ? "קורות החיים אינם מוכנים כרגע" : "קורות החיים מוכנים";

  return (
    <section
      aria-labelledby="route-heading"
      className="page-frame cv-page-enter max-lg:flex max-lg:min-h-[calc(100dvh-2.5rem)] max-lg:flex-col"
    >
      {/* Where the screen sits: on a phone the heading's own row - the way back to the
          Application, the heading with who the CV is for under it, and the template - on a
          wide screen the trail from the board. */}
      <header className="-mx-2 -mt-1.5 mb-3 flex items-center gap-1 lg:hidden">
        <Link
          aria-label="חזרה לקורות החיים"
          className="-ms-1 flex size-11 shrink-0 items-center justify-center rounded-control text-cv-text"
          to={routePaths.home(applicationId)}
        >
          <ChevronRight aria-hidden="true" className="size-icon-lg" />
        </Link>
        <div className="min-w-0 flex-1">
          {isPhone ? (
            <h1
              className="truncate text-heading-sm leading-6 font-extrabold tracking-tight text-cv-text"
              data-route-heading
              dir="auto"
              id="route-heading"
              tabIndex={-1}
            >
              {heading}
            </h1>
          ) : null}
          {detail === undefined ? null : (
            <p className="truncate text-caption text-cv-text-muted" dir="auto">
              {`${detail.application.target_role} · ${detail.application.company}`}
            </p>
          )}
        </div>
        {isPhone ? (
          <span className="flex shrink-0 items-center">
            {templateSwitcher}
            <ApplicationRecordMenu detail={detail} />
          </span>
        ) : null}
      </header>
      <nav aria-label="מיקום" className="mb-5.5 text-support text-cv-text-muted max-lg:hidden">
        <ol className="flex flex-wrap items-center gap-1.5">
          <li>
            <Link className="underline hover:text-cv-text" to={routePaths.home(applicationId)}>
              קורות החיים
            </Link>
          </li>
          <li aria-hidden="true">/</li>
          <li>
            {role === undefined ? (
              <Skeleton className="inline-block w-32 align-middle" />
            ) : (
              <span dir="auto">{role}</span>
            )}
          </li>
          <li aria-hidden="true">/</li>
          <li aria-current="page">מוכן למסירה</li>
        </ol>
      </nav>

      {/* Every stage a tap away, and the template beside them: changing it here returns
          the document to the editor, where its PDF is made again in the new one. */}
      <div className="mb-5.5 flex items-center gap-3 max-lg:mb-4">
        <div className="min-w-0 flex-1">
          <WorkflowStageRail applicationId={applicationId} detail={detail} stage="ready" />
        </div>
        {isPhone ? null : templateSwitcher}
        {isPhone ? null : <ApplicationRecordMenu detail={detail} />}
      </div>

      <div className="flex items-start gap-8">
        {isPhone ? null : page}

        <div className="flex min-w-0 flex-1 flex-col gap-4.5 max-lg:gap-4 lg:max-w-150">
          <div>
            {ready ? (
              <p className="mb-2 inline-flex items-center gap-1.25 rounded-pill bg-cv-surface-muted px-2.5 py-1 text-caption font-bold text-cv-text lg:mb-2.5">
                <Check aria-hidden="true" className="size-icon-sm" />
                מוכן
              </p>
            ) : null}
            {isPhone ? (
              detail === undefined ? null : (
                <p className="text-label text-cv-text-muted">{statement}</p>
              )
            ) : (
              <PageHeading description={detail === undefined ? undefined : statement} id="route-heading">
                {heading}
              </PageHeading>
            )}
          </div>

          <QueryState loading={detail === undefined} loadingState={readyLoading} />

          {detail === undefined ? null : (
            <>
              <PreparationAlerts detail={detail} screen="ready" />

              {ready ? null : (
                /* Reached from a link after the document changed. Nothing here is lost: the
                   editor holds the document as it is now, and approving and rendering it
                   again brings this step back. */
                <Callout
                  action={
                    <Link className={buttonClasses("primary")} to={routePaths.draft(applicationId)}>
                      <PencilLine aria-hidden="true" className="size-icon-md" />
                      מעבר לעורך הטיוטה
                    </Link>
                  }
                  title="המסמך השתנה מאז שהופק"
                  tone="neutral"
                >
                  שום דבר לא אבד: העורך מחזיק את המסמך כפי שהוא עכשיו.
                </Callout>
              )}

              {!ready ? null : (
                <>
                  {isPhone ? page : null}

                  {/* A wide screen's two commands, under the file they act on. A phone pins
                      the same two to its bottom edge instead. */}
                  {isPhone ? null : (
                    <div className="flex gap-2.5 *:flex-1">
                      {finish}
                      {downloadButton}
                    </div>
                  )}

                  <ListCard label="על המסמך">
                    <ListRow
                      icon={isPhone ? CircleHelp : undefined}
                      label="הסבר ההחלטות"
                      onClick={() => setDecisionOpen(true)}
                    />
                    {chosenFacts.length === 0 ? null : (
                      <ListRow
                        icon={isPhone ? BookOpen : undefined}
                        label="העובדות שנבחרו לקורות החיים"
                        onClick={() => setFactsOpen(true)}
                        trailing={String(chosenFacts.length)}
                      />
                    )}
                    <ListRow
                      icon={isPhone ? PencilLine : undefined}
                      label="עריכת קורות החיים"
                      to={routePaths.draft(applicationId)}
                    />
                  </ListCard>

                  <p className="text-support leading-6 text-cv-text-muted">
                    המסמך המוכן נשאר זמין כל עוד לא שונה. עריכה מחזירה אותו לטיוטה.
                  </p>
                </>
              )}
            </>
          )}
        </div>
      </div>

      {/* A phone's two commands: the bar pinned to the screen's bottom edge. */}
      {isPhone && ready && downloadButton !== null ? (
        <>
          {/* Takes what a short page leaves of the screen, so the bar stands at its bottom
              edge; the bar stays a child of the frame so `sticky` can pin it. */}
          <div aria-hidden="true" className="min-h-6 flex-1" />
          {pdfError === null ? null : (
            <ErrorCallout
              className="mb-3"
              error={pdfError}
              fallbackDetail="קורות החיים עצמם לא השתנו. אפשר לנסות שוב בעוד רגע."
              title="לא ניתן להכין את קובץ ה־PDF"
            />
          )}
          <CommitBar primary={downloadButton} {...(finish === null ? {} : { secondary: finish })} />
        </>
      ) : null}

      <Dialog
        headingId="ready-decision-heading"
        onClose={() => setDecisionOpen(false)}
        open={decisionOpen}
        size="wide"
        title="הסבר ההחלטות"
      >
        {decisionQuery.error === null ? (
          <DecisionDocument
            decision={decisionQuery.data}
            onDownload={() => {
              if (decisionQuery.data !== undefined) {
                downloadMarkdown(decisionQuery.data.markdown, "decision.md");
              }
            }}
            pending={decisionQuery.isPending}
          />
        ) : (
          <ErrorCallout
            error={decisionQuery.error}
            fallbackDetail="קורות החיים עצמם זמינים. אפשר לרענן את העמוד ולנסות שוב."
            title="לא ניתן לטעון את הסבר ההחלטה"
          />
        )}
      </Dialog>

      <Dialog
        headingId="ready-facts-heading"
        onClose={() => setFactsOpen(false)}
        open={factsOpen}
        title="העובדות שנבחרו לקורות החיים"
      >
        {/* The facts the document was built from, by their own words. */}
        <ul className="flex list-disc flex-col gap-1.5 ps-4 text-support text-cv-text">
          {chosenFacts.map((fact) => (
            <li dir="auto" key={fact.fact_id}>
              {fact.text}
            </li>
          ))}
        </ul>
      </Dialog>
    </section>
  );
};
