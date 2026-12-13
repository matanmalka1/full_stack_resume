import type { ApplicationDetail } from "@/api/contracts";
import type { WorkflowStage } from "../model/workflowStages";
import { useWorkflowSteps } from "./PreparationWorkflowSteps";
import { WorkflowStepsRail } from "./WorkflowStepsRail";

interface WorkflowStageRailProps {
  applicationId: string;
  detail: ApplicationDetail | undefined;
  /* The stage the open screen is. */
  stage: WorkflowStage;
}

/* The same four stages every screen of one Application's CV draws, for a screen whose
   header is its own rather than `StepFrame`'s: the editor and the ready document. One
   rail on every step is what lets a reader move between them directly. */
export const WorkflowStageRail = ({ applicationId, detail, stage }: WorkflowStageRailProps) => {
  const steps = useWorkflowSteps(stage, applicationId, detail);
  return <WorkflowStepsRail label="שלבי הכנת קורות החיים" steps={steps} />;
};
