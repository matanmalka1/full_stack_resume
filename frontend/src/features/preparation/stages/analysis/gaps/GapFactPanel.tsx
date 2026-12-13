import { useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";

import type { Fact, GapQuestionSet, ProfileName } from "@/api/contracts";
import { factAttachmentTargetsQueryOptions } from "@/api/facts";
import { Button } from "@/ui/Button";
import { Callout } from "@/ui/Callout";
import { ErrorCallout } from "@/ui/ErrorCallout";
import { Field } from "@/ui/Field";
import { Select } from "@/ui/Select";
import { useConfirmAndUseGapFact } from "../../../api/gapQuestions";
import { gapFactRendering } from "../../../model/gapQuestions";
import { GapFactEditDialog } from "./GapFactEditDialog";

/* Where the fact can be put to use at once: the document built on the analysis these
   questions are about, under its Profile. Absent, the fact is only saved. */
export interface GapFactUseTarget {
  analysisId: string;
  profile: ProfileName;
}

/* The fact drafted from one answer: its wording, and the reader's way on from it - use it
   in the document. A fact is saved ready to use, as every fact is; coverage moves only
   when the analysis runs again, and the copy says so. A fact written before facts were
   saved ready to use can still be corrected in place, and using it confirms it. */
export const GapFactPanel = ({
  applicationId,
  fact,
  language,
  useTarget,
}: {
  applicationId: string;
  fact: Fact;
  language: GapQuestionSet["language"];
  useTarget: GapFactUseTarget | null;
}) => {
  const id = useId();
  const [editing, setEditing] = useState(false);
  const use = useConfirmAndUseGapFact(applicationId, fact.fact_id);

  if (fact.status === "deleted") return null;

  return (
    /* A region of the question's card, set off by a hairline rather than a second card. */
    <div className="flex flex-col gap-3 border-t border-cv-hairline pt-3">
      <p className="text-support font-bold text-cv-text-muted">העובדה שנוסחה מהתשובה</p>
      <p className="text-body leading-relaxed font-bold text-cv-text" dir="auto">
        {gapFactRendering(fact, language)}
      </p>

      {use.isSuccess ? (
        // oxlint-disable-next-line jsx-a11y/prefer-tag-over-role
        <Callout role="status" title="העובדה צורפה לקורות החיים" tone="success">
          הטיוטה הבאה תוכל להשתמש בה. כדי שהכיסוי של הדרישה יתעדכן יש להריץ את הניתוח מחדש.
        </Callout>
      ) : (
        <>
          <p className="text-support leading-6 text-cv-text-muted">
            העובדה נשמרה. כדי שהכיסוי של הדרישה יתעדכן יש להריץ את הניתוח מחדש.
          </p>
          {fact.status === "pending" ? (
            <div>
              <Button onClick={() => setEditing(true)} size="compact" variant="secondary">
                עריכה
              </Button>
            </div>
          ) : null}
          {useTarget === null ? null : (
            <UseInDraft
              factId={fact.fact_id}
              onUse={(section) =>
                use.mutate({ job_analysis_id: useTarget.analysisId, profile: useTarget.profile, section })
              }
              pending={use.isPending}
              profile={useTarget.profile}
            />
          )}
          {use.error === null ? null : (
            <ErrorCallout
              error={use.error}
              fallbackDetail="העובדה לא השתנתה. אפשר לנסות שוב."
              title="העובדה לא צורפה"
            />
          )}
        </>
      )}
      {editing ? (
        <GapFactEditDialog
          applicationId={applicationId}
          fact={fact}
          headingId={`${id}-edit`}
          onClose={() => setEditing(false)}
          open={editing}
        />
      ) : null}
    </div>
  );
};

/* Attach the fact to a section of the document's Profile. The sections come from the
   attachment targets the fact store reports for this fact. */
const UseInDraft = ({
  factId,
  onUse,
  pending,
  profile,
}: {
  factId: string;
  onUse: (section: string) => void;
  pending: boolean;
  profile: ProfileName;
}) => {
  const targets = useQuery(factAttachmentTargetsQueryOptions(factId));
  const sections = targets.data?.profiles.find((target) => target.profile === profile)?.sections ?? [];
  const [chosen, setChosen] = useState<string | null>(null);
  const section = chosen ?? sections[0]?.section ?? null;

  if (sections.length === 0 || section === null) return null;

  return (
    <div className="cv-fields-compact flex flex-col gap-2 border-t border-cv-hairline pt-3">
      <Field label="סעיף בקורות החיים">
        {(control) => (
          <Select {...control} onChange={(event) => setChosen(event.target.value)} value={section}>
            {sections.map((item) => (
              <option key={item.section} value={item.section}>
                {item.label}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <div>
        <Button className="max-lg:w-full" onClick={() => onUse(section)} pending={pending} size="compact">
          שימוש בטיוטה
        </Button>
      </div>
    </div>
  );
};
