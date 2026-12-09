/* The CV preparation feature's public surface: where one Application's document work
   stands, what it is waiting on, and the vocabulary that names both.

   An Application has no screen of its own; its address opens one of these steps. The
   split matters in one direction: `applications` may reach in here, and nothing here
   reaches back - the labels below are preparation's own words, which is why the board,
   the draft editor and the ready screen read them from here rather than from the
   Application feature they used to sit in.

   A consumer that needs something not listed here needs it added here, not imported from
   inside. */

/* The four stages' names, for the new-job screen's stepper: the step before an
   Application exists draws the same stages without a record to locate it in. */
export { workflowStageLabels, workflowStageShortLabels, workflowStages } from "./model/workflowStages";
/* The stage rail, for a step whose header is its own rather than the preparation
   screens' frame: the Application hub, the draft editor and the ready document. */
export { WorkflowStageRail } from "./components/WorkflowStageRail";
/* The Application's own commands (details, posting, delete) behind the ⋮ on every step's
   heading row: there is no screen for the record itself. */
export { ApplicationRecordMenu } from "./components/ApplicationRecordMenu";
/* What the projection is refusing and why, with the way to the control that answers it.
   The draft editor and the ready screen report the same review reasons and warnings this
   screen does, so it
   renders this region rather than a thinner copy of it that names a blocker without
   naming a way out. */
export { PreparationAlerts } from "./stages/alerts/PreparationAlerts";

/* What the projection is asking the reader to decide, for a caller that counts it into a
   badge. Where those decisions are taken stays inside. */

export { preparationResumeDestinationFromDetail } from "./model/actionDestinations";
export {
  classificationFieldLabels,
  emphasisLabels,
  fitLevelLabel,
  languageLabels,
  profileLabels,
  trackLabel,
} from "./model/analysisLabels";
export { ReasonCallout, ReasonDetails } from "./components/ReasonCallout";
/* The requirements of the analysis the document is pinned to, for the editor to mark
   against its own draft; and the one way to record a fact for a requirement nothing
   supports, which the analysis step's rows offer too. */
export { documentRequirements } from "./model/documentRequirements";
export { RequirementFactAction } from "./components/RequirementFactAction";
export { preparationStateLabels, reasonTitle } from "./model/preparationLabels";
