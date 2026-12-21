import { Scissors } from "lucide-react";
import { useState } from "react";

import type { PageFitReport } from "@/api/contracts";
import { type DocumentOutline, outlineClaims } from "@/api/documents";
import { Button } from "@/ui/Button";
import { Checkbox } from "@/ui/Checkbox";
import { cardClasses } from "@/ui/surface";
import { pagesLabel } from "@/features/operations";
import { useDraftPageCount } from "../hooks/useDraftPageCount";

interface DraftPageFitPanelProps {
  applicationId: string;
  documentHash: string;
  /* Every command that changes the draft waits while a run is live. */
  locked: boolean;
  onRemove: (claimIds: string[]) => void;
  /* The draft on screen, removals still being saved included. */
  outline: DocumentOutline;
  report: PageFitReport;
}

/* Where a proposed line sits. A heading that only repeats its section says nothing twice. */
const lineContext = ({ heading, section }: { heading?: string | null; section: string }) =>
  heading == null || heading === section ? section : `${section} · ${heading}`;

/* A new draft that ran past its page limit, and the lines the engine suggests removing
   (product-spec §10). The draft holds them all until the reader decides: take the
   suggestion, keep some of its lines, remove others from the draft itself, or leave it.
   Only creating the PDF refuses a document over the limit, and the panel says so.

   It goes once the saved version is measured to fit, whichever lines made it fit. */
export const DraftPageFitPanel = ({
  applicationId,
  documentHash,
  locked,
  onRemove,
  outline,
  report,
}: DraftPageFitPanelProps) => {
  const [dismissed, setDismissed] = useState(false);
  /* What the reader chose to keep, so a line is part of the suggestion until they say. */
  const [kept, setKept] = useState<ReadonlySet<string>>(new Set());
  const { count, pending } = useDraftPageCount(applicationId, documentHash);

  const pages = count?.pages ?? report.pages;
  if (dismissed || (pages != null && pages <= report.maximum)) return null;

  const texts = new Map(outlineClaims(outline).map((claim) => [claim.claim_id, claim.text]));
  const lines = (report.proposed ?? []).filter((line) => texts.has(line.claim_id));
  const chosen = lines.filter((line) => !kept.has(line.claim_id)).map((line) => line.claim_id);
  /* The suggestion was just taken: nothing to say until the shorter version is counted. */
  if (pending && lines.length === 0) return null;
  const limit = pagesLabel(report.maximum);

  const toggle = (claimId: string, remove: boolean) => {
    const next = new Set(kept);
    if (remove) next.delete(claimId);
    else next.add(claimId);
    setKept(next);
  };

  return (
    <section aria-labelledby="page-fit-heading" className={cardClasses("flex flex-col gap-3 p-4 max-lg:p-3.5")}>
      <h2 className="flex items-center gap-2 text-label font-bold text-cv-text" id="page-fit-heading">
        <Scissors aria-hidden="true" className="size-icon-md text-cv-text-muted" />
        {pages == null ? `הטיוטה ארוכה מ־${limit}` : `הטיוטה תופסת ${pagesLabel(pages)}, והמגבלה היא ${limit}`}
      </h2>
      <p className="text-support leading-relaxed text-cv-text-muted">
        {lines.length === 0
          ? "אין הצעה לשורות להסרה. אפשר להסיר או לקצר שורות בטיוטה."
          : report.status === "over"
            ? "אלה השורות שכדאי להסיר קודם, אבל הסרתן לא תספיק. אפשר גם לקצר או להסיר שורות אחרות בטיוטה."
            : "הצעה לשורות להסרה, לפי סדר העדיפות בפרופיל. אפשר להשאיר חלק מהן, או להסיר שורות אחרות בטיוטה."}{" "}
        ה־PDF לא ייווצר כל עוד המסמך חורג מהמגבלה.
      </p>
      {lines.length === 0 ? null : (
        <ul aria-label="שורות שמוצע להסיר" className="flex flex-col gap-2.5">
          {lines.map((line) => (
            <li key={line.claim_id}>
              <Checkbox
                checked={!kept.has(line.claim_id)}
                onChange={(event) => toggle(line.claim_id, event.currentTarget.checked)}
              >
                <span className="flex flex-col gap-0.5">
                  <span className="text-caption text-cv-text-muted" dir="auto">
                    {lineContext(line)}
                  </span>
                  <span className="text-support leading-6 text-cv-text" dir="auto">
                    {texts.get(line.claim_id)}
                  </span>
                </span>
              </Checkbox>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <Button onClick={() => setDismissed(true)} size="compact" variant="quiet">
          {lines.length === 0 ? "סגירה" : "התעלמות מההצעה"}
        </Button>
        {lines.length === 0 ? null : (
          <Button disabled={locked || chosen.length === 0} onClick={() => onRemove(chosen)} size="compact">
            {chosen.length === 1 ? "הסרת השורה שנבחרה" : `הסרת ${chosen.length} השורות שנבחרו`}
          </Button>
        )}
      </div>
    </section>
  );
};
