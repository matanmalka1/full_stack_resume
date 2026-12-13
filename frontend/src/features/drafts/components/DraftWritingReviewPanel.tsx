import type { WritingReviewFinding, WritingReviewReport } from "@/api/contracts";
import { Button } from "@/ui/Button";
import { ErrorCallout } from "@/ui/ErrorCallout";
import { cardClasses } from "@/ui/surface";

/* What each finding is, in the reader's words. Keyed by the generated union, so a code the
   backend adds fails the build instead of reaching the screen untranslated. */
const writingReviewCodeLabels: Record<WritingReviewFinding["code"], string> = {
  "weak-opener": "פתיחה חלשה",
  "first-person": "גוף ראשון",
  "duty-not-result": "תפקיד בלי תוצאה",
  vague: "ניסוח כללי",
};

interface DraftWritingReviewPanelProps {
  /* The projection offers `review_writing`; absent, the control is not drawn at all. */
  available: boolean;
  disabled: boolean;
  error: unknown;
  onShowClaim: (claimId: string) => void;
  onStart: () => void;
  pending: boolean;
  /* The newest review of exactly the document on screen, or none. */
  review: WritingReviewReport | null | undefined;
}

/* The AI reading of how the lines are written, beside the lines it is about.

   Advice only: nothing here blocks the check or the approval, and nothing is rewritten.
   A finding names a line; pressing it opens that line, where the reader decides what, if
   anything, to change. The review describes one exact version, so the document read stops
   carrying it the moment the draft is edited - there is nothing stale to hide here. */
export const DraftWritingReviewPanel = ({
  available,
  disabled,
  error,
  onShowClaim,
  onStart,
  pending,
  review,
}: DraftWritingReviewPanelProps) => {
  if (!available && (review === null || review === undefined)) return null;
  const findings = review?.findings ?? [];
  return (
    <section
      aria-labelledby="draft-writing-review-heading"
      className={cardClasses("flex flex-col gap-2.5 p-4 max-lg:px-3.5 max-lg:py-2.5")}
    >
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-support font-medium text-cv-text-muted" id="draft-writing-review-heading">
          בדיקת ניסוח
        </h2>
        {available ? (
          <Button
            disabled={disabled}
            onClick={onStart}
            pending={pending}
            pendingLabel="שולח…"
            size="compact"
            variant="secondary"
          >
            {review === null || review === undefined ? "בדיקה עם AI" : "בדיקה חוזרת"}
          </Button>
        ) : null}
      </div>

      {review === null || review === undefined ? (
        /* On a phone the title and the button say enough; what the review is not - a
           change to the draft - is said again by every finding it returns. */
        <p className="text-support leading-6 text-cv-text-muted max-lg:hidden">
          קריאה של השורות והערות על ניסוח חלש. ההערות הן המלצה בלבד ואינן משנות את הטיוטה.
        </p>
      ) : findings.length === 0 ? (
        <p className="text-support leading-6 text-cv-text">לא נמצא ניסוח חלש בגרסה הזו.</p>
      ) : (
        <ul aria-label="הערות על הניסוח" className="flex flex-col gap-2">
          {findings.map((finding) => (
            <li key={`${finding.claim_id}:${finding.code}`}>
              <button
                className="flex w-full flex-col gap-0.5 rounded-item px-2 py-1.5 text-start hover:bg-cv-surface-muted focus-visible:bg-cv-surface-muted"
                onClick={() => onShowClaim(finding.claim_id)}
                type="button"
              >
                <span className="text-caption font-bold text-cv-text">{writingReviewCodeLabels[finding.code]}</span>
                <span className="truncate text-caption text-cv-text-muted" dir="auto" title={finding.text}>
                  {finding.text}
                </span>
                <span className="text-support leading-6 text-cv-text" dir="auto">
                  {finding.note}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}

      {error === null || error === undefined ? null : (
        <ErrorCallout error={error} fallbackDetail="הטיוטה לא השתנתה. אפשר לנסות שוב." title="בדיקת הניסוח לא הופעלה" />
      )}
    </section>
  );
};
