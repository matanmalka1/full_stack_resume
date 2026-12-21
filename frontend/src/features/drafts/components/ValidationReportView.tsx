import { useState } from "react";

import type { ValidationReport } from "@/api/contracts";
import { DisclosureSummary } from "@/ui/Disclosure";
import { localizedValidationIssue, validationIssueLine } from "@/ui/errorMessages";

/* What the content check found, all of it advice: nothing here stops the approval. The
   findings are folded behind their own count rather than printed one full-width callout
   each beside the lines they are about. */
export const ValidationReportView = ({ report }: { report: ValidationReport }) => {
  const [warningsOpen, setWarningsOpen] = useState(false);
  const warnings = report.issues;

  return (
    <div className="flex flex-col gap-3">
      {warnings.length === 0 ? null : (
        <details
          className="rounded-control border border-cv-warning/25 bg-cv-warning-soft px-3 py-2"
          onToggle={(event) => setWarningsOpen(event.currentTarget.open)}
        >
          <DisclosureSummary className="text-support font-semibold text-cv-warning" open={warningsOpen}>
            {warnings.length === 1 ? "הערה אחת" : `${warnings.length} הערות`} - האישור אינו תלוי בהן
          </DisclosureSummary>
          <ul className="mt-2 flex flex-col gap-1.5">
            {warnings.map((issue) => (
              <li className="text-support leading-6 text-cv-text" key={`${issue.code}:${issue.message}`}>
                <span dir={localizedValidationIssue(issue.code, issue.message) === issue.message ? "auto" : undefined}>
                  {localizedValidationIssue(issue.code, issue.message)}
                </span>
                {validationIssueLine(issue.message) === null ? null : (
                  <span className="block text-caption leading-5 text-cv-text-muted" dir="auto">
                    {validationIssueLine(issue.message)}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </details>
      )}

      {warnings.length === 0 ? <p className="text-support leading-6 text-cv-success">לא נמצאו הערות.</p> : null}
    </div>
  );
};
