import { ChevronLeft, RefreshCw, Settings, Sparkle } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import type { ApplicationDetail } from "@/api/contracts";
import { aiAvailability } from "@/api/settings";
import { routePaths } from "@/navigation/routePaths";
import { Button, buttonClasses } from "@/ui/Button";
import { useWorkflowCommands } from "../../api/mutations";
import { workflowActionPlan } from "../../model/workflowActionPlan";
import { BuildFromAnalysisDialog } from "./BuildFromAnalysisDialog";

/* The analysis step's way on to the draft, as one command.

   A document with content opens in the editor. Before that, the step itself does what
   leads there: it re-pins the document to a newer analysis when the projection asks for
   that, and otherwise creates the draft - the run takes the screen and moves on to the
   editor when the draft arrives. There is no screen between the analysis and the editor
   whose only content would be this button.

   A refused command is the page's to report, under the analysis rather than inside a
   header or a phone's pinned bar, so the error goes up through `onError`. */
export const DraftCommand = ({
  detail,
  draftHref,
  onError,
  onQueued,
  operationLive,
}: {
  detail: ApplicationDetail;
  /* The editor, once the document has content to open in it. */
  draftHref: string | undefined;
  onError: (error: Error | null) => void;
  onQueued: (operationId: string) => void;
  operationLive: boolean;
}) => {
  const plan = workflowActionPlan(detail);
  const { commandsBlocked, draft, error, rebuild, settings, workInFlight } = useWorkflowCommands(
    detail,
    plan,
    onQueued,
    operationLive,
  );
  const [rebuildOpen, setRebuildOpen] = useState(false);
  const closeRebuild = () => setRebuildOpen(false);
  const ai = aiAvailability(settings);

  useEffect(() => onError(error), [error, onError]);

  /* A newer analysis than the document's leads: drafting from the old one would write a
     CV against a reading the reader has already replaced. */
  if (plan.buildFromAnalysis !== null) {
    const discards = plan.buildFromAnalysis.discardsContent;
    return (
      <>
        <Button
          className="shadow-action"
          disabled={commandsBlocked}
          onClick={() => (discards ? setRebuildOpen(true) : rebuild.mutate())}
          pending={rebuild.isPending}
          pendingLabel="בונה מחדש…"
          size="default"
        >
          <RefreshCw aria-hidden="true" className="size-icon-md shrink-0" />
          בנייה מחדש מהניתוח החדש
        </Button>
        <BuildFromAnalysisDialog
          commandsBlocked={commandsBlocked}
          onClose={closeRebuild}
          onConfirm={() => rebuild.mutate(undefined, { onSuccess: closeRebuild })}
          open={rebuildOpen}
          pending={rebuild.isPending}
        />
      </>
    );
  }

  if (draftHref !== undefined) {
    return (
      <Link className={buttonClasses("primary", "shadow-action")} to={draftHref}>
        המשך לטיוטה
        <ChevronLeft aria-hidden="true" className="size-icon-md shrink-0" />
      </Link>
    );
  }

  if (plan.createDraft === null) return null;

  /* Writing the draft is an AI call: with no provider the one thing that helps is the
     settings, so that is the command rather than a button that cannot be pressed. */
  if (ai === "missing") {
    return (
      <Link className={buttonClasses("primary", "shadow-action")} to={routePaths.settings}>
        <Settings aria-hidden="true" className="size-icon-md shrink-0" />
        הגדרת ספק AI ליצירת טיוטה
      </Link>
    );
  }

  return (
    <Button
      className="shadow-action"
      disabled={workInFlight || ai !== "available"}
      onClick={() => draft.mutate()}
      pending={draft.isPending}
      pendingLabel="יוצר טיוטה…"
      size="default"
    >
      <Sparkle aria-hidden="true" className="size-icon-md shrink-0" />
      יצירת טיוטה
    </Button>
  );
};
