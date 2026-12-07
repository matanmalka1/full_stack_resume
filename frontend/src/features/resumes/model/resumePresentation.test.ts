import { describe, expect, it } from "vitest";

import type { ApplicationListItem } from "@/api/contracts";
import { applicationAttention } from "./resumePresentation";

describe("application attention", () => {
  const application = (overrides: Partial<ApplicationListItem> = {}): ApplicationListItem =>
    ({ id: "a", review_reasons: [], warnings: [], ...overrides }) as ApplicationListItem;

  const reason = {
    code: "PENDING_FACT_REQUIRES_RESOLUTION",
    message: "m",
    entity_references: {},
    allowed_resolution_actions: [],
  };
  const warning = { code: "DOCUMENT_ON_OLDER_ANALYSIS", message: "m", entity_references: {} };

  /* A warning disables nothing, so only a review reason asks for the reader. */
  it("answers only for a review reason", () => {
    expect(applicationAttention(application({ warnings: [warning] }))).toBeNull();
    expect(applicationAttention(application({ review_reasons: [reason] }))).not.toBeNull();
  });
});
