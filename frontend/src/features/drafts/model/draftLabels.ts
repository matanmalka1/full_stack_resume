import type { ClaimType, DraftClaim } from "@/api/contracts";

/* Exhaustive over the generated union. A claim type added to the backend fails this
   build rather than reaching a screen as an untranslated value. This is the same reason
   `preparation_state` and `is_terminal` were typed at the boundary in the first place.

   Selection outcomes and omission reasons are the selection's vocabulary rather than the
   content's, and both the preparation screen and this editor say them, so they live
   with the selection in `@/features/preparation`. */

/* Where a line came from, in the few words its row's status line spends on it, as the
   design words it: a line copied, combined or derived from facts is "from the pool"; one
   worded anew, by the AI or by the reader, says so. */
export const claimTypeLabels: Record<ClaimType, string> = {
  canonical: "מתוך המאגר",
  composite: "משולב מכמה עובדות",
  derived: "נגזר מהמאגר",
  written: "נוסח מחדש",
  headline: "מהפרופיל",
};

const claimTypeExplanations: Record<ClaimType, string> = {
  canonical: "השורה היא הנוסח המדויק של העובדה במאגר, בלי שינוי.",
  composite: "השורה מחברת כמה עובדות מהמאגר לשורה אחת לפי תבנית קבועה. העובדות עצמן לא השתנו.",
  derived: "השורה נגזרה מהעובדה לפי כלל ניסוח קבוע. המשמעות לא השתנתה.",
  written: "השורה נוסחה מחדש על בסיס העובדות המקושרות אליה.",
  headline: "שורת הכותרת של קורות החיים. היא נבנית מהפרופיל ולא מהעובדות שנבחרו לטיוטה.",
};

/* A line no fact stands behind was written by the reader. It is allowed as it is. */
export const isUnlinked = (claim: DraftClaim): boolean =>
  claim.fact_ids.length === 0 && claim.style !== "headline" && claim.style !== "contact";

export const claimOriginLabel = (claim: DraftClaim): string =>
  isUnlinked(claim) ? "נכתב ידנית" : claimTypeLabels[claim.claim_type];

export const claimOriginExplanation = (claim: DraftClaim): string =>
  isUnlinked(claim)
    ? "השורה נכתבה ידנית ואינה מקושרת לעובדה. היא נשארת כפי שנכתבה, ואפשר לשמור אותה כעובדה לשימוש גם במועמדויות אחרות."
    : claimTypeExplanations[claim.claim_type];
