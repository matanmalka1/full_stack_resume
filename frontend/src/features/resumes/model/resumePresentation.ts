import type { ApplicationListItem } from "@/api/contracts";
import { reasonTitle } from "@/features/preparation";

/* The title of the first reason an Application needs a decision on, or null when nothing
   blocks it. Only review reasons count: a warning disables nothing (§8), and it shows on
   the preparation step it concerns. The same predicate the server's `needs_attention`
   preset answers. */
export const applicationAttention = (item: ApplicationListItem): string | null => {
  const first = item.review_reasons[0];
  return first === undefined ? null : reasonTitle(first.code, "נדרשת החלטה לפני המשך");
};
