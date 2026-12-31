/* The facts feature's public surface: exactly what the draft editor reaches the
   knowledge store through, and nothing deeper. A consumer that needs something not
   listed here needs it added here, not imported from inside. */
export { useCaptureClaimFact } from "./api/mutations";
export { useFactDetail } from "./api/queries";
export { FactEventHistory } from "./components/FactEventHistory";
/* The one way a fact is written by hand, so a gap named elsewhere (a job requirement with
   no supporting fact) opens the same form as the pool. Editing one is the same dialog
   wherever the fact is shown. */
export { FactCreationDialog } from "./components/FactCreationDialog";
export { FactEditDialog } from "./components/FactEditDialog";
export { FactCoreFields, FactSourceField, FactTagsField } from "./components/FactFormFieldset";
export { emptyFactForm, parseFactTags, type FactFormFields } from "./model/factForm";
export { factLabelInLanguage } from "./model/factLabels";
