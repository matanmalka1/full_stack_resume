import { Button } from "@/ui/Button";
import { Callout } from "@/ui/Callout";
import type { ApplicationIntakeFields } from "../model/applicationIntake";

interface SharedPostingNoticeProps {
  /* The draft a shared posting took the form from, while it can still be restored. */
  displacedDraft: ApplicationIntakeFields | null;
  /* Something was shared that held neither a link nor a posting. */
  emptyShare: boolean;
  onDismiss: () => void;
  onRestore: () => void;
}

const draftName = (draft: ApplicationIntakeFields): string => {
  const name = [draft.target_role.trim(), draft.company.trim()].filter((part) => part !== "").join(" · ");
  return name === "" ? "משרה ללא שם" : name;
};

/* What a share into this screen did to what was here before, and what it could not use. */
export const SharedPostingNotice = ({ displacedDraft, emptyShare, onDismiss, onRestore }: SharedPostingNoticeProps) => {
  if (displacedDraft !== null) {
    return (
      <Callout
        action={
          <div className="flex flex-wrap gap-2">
            <Button onClick={onRestore} size="compact" type="button" variant="secondary">
              שחזור הטיוטה הקודמת
            </Button>
            <Button onClick={onDismiss} size="compact" type="button" variant="quiet">
              הבנתי
            </Button>
          </div>
        }
        // oxlint-disable-next-line jsx-a11y/prefer-tag-over-role
        role="status"
        title="המשרה ששותפה החליפה טיוטה קודמת"
        tone="neutral"
      >
        {/* The draft's name is usually English inside a Hebrew sentence; isolated, it keeps
            its own direction without reordering the sentence around it. */}
        הטיוטה של <bdi className="font-bold text-cv-text">{draftName(displacedDraft)}</bdi> לא נשמרה כמועמדות. אפשר
        לשחזר אותה במקום המשרה ששותפה.
      </Callout>
    );
  }
  if (emptyShare) {
    return (
      <Callout
        action={
          <Button onClick={onDismiss} size="compact" type="button" variant="quiet">
            הבנתי
          </Button>
        }
        // oxlint-disable-next-line jsx-a11y/prefer-tag-over-role
        role="status"
        title="לא נמצא קישור במה ששותף"
        tone="neutral"
      >
        אפשר לשתף את המשרה מהאפליקציה שוב, או להדביק כאן את הקישור או את טקסט המודעה.
      </Callout>
    );
  }
  return null;
};
