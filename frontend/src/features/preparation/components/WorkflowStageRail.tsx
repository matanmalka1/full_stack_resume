import type { ApplicationDetail } from "@/api/contracts";
import { type WorkflowStage, stageForPreparationState } from "../model/workflowStages";
import { useWorkflowSteps } from "./PreparationWorkflowSteps";
import { WorkflowStepsRail } from "./WorkflowStepsRail";

interface WorkflowStageRailProps {
  applicationId: string;
  detail: ApplicationDetail | undefined;
  /* The stage the open screen is. Absent on a screen that is no stage of its own - the
     Application hub - which then follows the projection: the rail marks where the work
     stands, and the hub's own chip (intake) is the one drawn as open. */
  stage?: WorkflowStage;
}

/* The same four stages every screen of one Application's CV draws, for a screen whose
   header is its own rather than `StepFrame`'s: the hub, the editor and the ready
   document. One rail on every step is what lets a reader move between them directly
   instead of backing out to the Application and in again. */
export const WorkflowStageRail = ({ applicationId, detail, stage }: WorkflowStageRailProps) => {
  const shown: WorkflowStage =
    stage ?? (detail === undefined ? "analysis" : stageForPreparationState[detail.preparation_state]);
  const steps = useWorkflowSteps(shown, applicationId, detail);
  return <WorkflowStepsRail label="שלבי הכנת קורות החיים" steps={steps} />;
};
