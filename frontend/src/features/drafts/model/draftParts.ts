import type { EditableDocument } from "./drafts.types";

/* One part of the CV as the editor's navigation names it: the opening lines, or one
   section of the outline. */
export interface DraftPart {
  id: string;
  name: string;
}

export const IDENTITY_PART = "identity";
export const sectionPartId = (index: number): string => `draft-section-${index}`;

/* The parts the outline is read in, in the CV's own order: the opening lines, then every
   section the projection named. */
export const draftParts = (draft: EditableDocument): DraftPart[] => [
  { id: IDENTITY_PART, name: "פרטים" },
  ...draft.outline.sections.map((section, index) => ({
    id: sectionPartId(index),
    name: section.name,
  })),
];

/* The part a claim sits in, so a jump to a line opens its part first. */
export const partOfClaim = (draft: EditableDocument, claimId: string): string | undefined => {
  if ([draft.outline.headline, ...draft.outline.contacts].some((claim) => claim.claim_id === claimId)) {
    return IDENTITY_PART;
  }
  const index = draft.outline.sections.findIndex((section) =>
    section.claims.some((claim) => claim.claim_id === claimId),
  );
  return index === -1 ? undefined : sectionPartId(index);
};

/* The part opened when the reader has not chosen one: the first section, or the opening
   lines when the outline has no section. */
export const defaultPart = (parts: DraftPart[]): string => (parts[1] ?? parts[0])?.id ?? IDENTITY_PART;
