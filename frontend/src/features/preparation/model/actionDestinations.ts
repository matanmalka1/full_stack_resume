import type { ApplicationDetail, ApplicationListItem, OperationType } from "@/api/contracts";
import { routePaths } from "@/navigation/routePaths";

/* Which backend action names this frontend has actually built a screen for.

   It is a route table keyed by the backend's own action vocabulary, not a second
   workflow state machine: it decides nothing about availability, which stays the §9
   projection's answer through `available_actions`. It exists so that "this action now
   has a screen" is one fact in one place - the context screen links to it and the review
   reason stops promising it is coming - rather than two that drift apart.

   An action absent from the table has no screen yet, which is the honest default. */

const destinations: Record<string, (applicationId: string) => string> = {
  /* The analysis step is where an analysis is run and read; a run in progress is reported
     there too, so a resumed analysis lands on it. */
  analyze: routePaths.analysis,
  /* The matching settings are a screen of their own beneath the analysis. */
  edit_matching_configuration: routePaths.matching,
  /* Gap questions are asked and answered on the analysis step, under the requirements
     they are about. */
  ask_gap_questions: routePaths.analysis,
  /* Creating the draft, and re-pinning the document to a newer analysis before it, are the
     analysis step's commands: its way on to the draft. */
  build_from_analysis: routePaths.analysis,
  create_draft: routePaths.analysis,
  /* The Draft Editor is where the patch is issued, so the commands it carries all lead
     to it. The regeneration commands and the fact resolution are controls on that screen
     rather than screens of their own: they act on the claim the user is looking at, and a
     separate destination would ask them to find it twice. `confirm_and_use_fact` in
     particular is the terminal state of an ordinary editing mistake - a claim that lost its
     fact link - and its control is `ClaimFactResolution`, which is already on that screen
     beside the claim it repairs. */
  edit: routePaths.draft,
  confirm_and_use_fact: routePaths.draft,
  regenerate_claim: routePaths.draft,
  regenerate_section: routePaths.draft,
  /* The writing review reads the document the editor holds, and its findings sit there. */
  review_writing: routePaths.draft,
  /* Checking, approval and render are states of the draft editor, not screens beside it.
     All three act on the document the editor is holding, so they resolve to that one
     destination: the panel that reports the check, the dialog that approves and the panel
     that renders are already there when the user arrives. */
  check: routePaths.draft,
  approve: routePaths.draft,
  render: routePaths.draft,
  /* What is done with a Ready document - taking its file - is the ready step's. */
  download_pdf: routePaths.ready,
};

export const actionDestination = (action: string, applicationId: string): string | null =>
  destinations[action]?.(applicationId) ?? null;

/* Re-enter the guided flow at the work the server currently recommends. The fallback is
   deliberately about what the document already is, not about deciding what work is
   allowed: a document with content opens in its editor and a Ready one opens as the
   finished document. Availability and recommendation remain projection-owned. */
type ResumeProjection = Pick<
  ApplicationListItem,
  "id" | "preparation_state" | "recommended_action" | "active_operation"
>;

const operationActions: Record<OperationType, string> = {
  analyze_job: "analyze",
  create_draft: "create_draft",
  regenerate_section: "regenerate_section",
  regenerate_claim: "regenerate_claim",
  render_document: "render",
  ask_gap_questions: "ask_gap_questions",
  /* An answer is drafted on the screen that asked the question. */
  draft_gap_fact: "ask_gap_questions",
  review_writing: "review_writing",
};

const resumeDestination = (application: ResumeProjection): string => {
  /* Running work owns the entry point even when the document is Ready. This chooses its
     host screen, without creating work or changing permissions. */
  const operation = application.active_operation;
  if (operation != null && operation.application_id === application.id) {
    const destination = actionDestination(operationActions[operation.operation_type], application.id);
    if (destination !== null) return destination;
  }
  const recommended =
    application.recommended_action == null ? null : actionDestination(application.recommended_action, application.id);

  if (recommended !== null) {
    return recommended;
  }

  if (application.preparation_state === "ready") {
    return routePaths.ready(application.id);
  }

  if (application.preparation_state === "draft_in_progress" || application.preparation_state === "approved") {
    return routePaths.draft(application.id);
  }

  /* Before a document has content the work is the analysis step's. */
  return routePaths.analysis(application.id);
};

export const preparationResumeDestination = (application: ApplicationListItem): string =>
  resumeDestination(application);

/* Duplicate detection intentionally returns identity evidence only. Its resume route can
   read the full projection before choosing a screen, so the duplicate contract does not
   grow a second, soon-stale copy of workflow state merely to build a link. */
export const preparationResumeDestinationFromDetail = (applicationId: string, detail: ApplicationDetail): string =>
  resumeDestination({
    id: applicationId,
    active_operation: detail.active_operation,
    preparation_state: detail.preparation_state,
    recommended_action: detail.recommended_action,
  });

/* Which of the screens above the reader is on. An alert region is rendered on more than
   one of them, and whether it offers a way to the control that resolves a reason depends
   on whether that control is already where the reader is standing - a question only the
   screen can answer, so it says which one it is rather than each caller re-deriving it. */
export type PreparationScreen = "preparation" | "draft" | "ready";

/* "preparation" is the analysis step: the one preparation screen that reports alerts. */
export const screenPath = (screen: PreparationScreen, applicationId: string): string =>
  screen === "draft"
    ? routePaths.draft(applicationId)
    : screen === "ready"
      ? routePaths.ready(applicationId)
      : routePaths.analysis(applicationId);
