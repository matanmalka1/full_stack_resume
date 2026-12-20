import { CircleCheck, ShieldAlert, TriangleAlert } from "lucide-react";

import { useState } from "react";

import type { ValidationReport } from "@/api/contracts";
import { Callout } from "@/ui/Callout";
import { DisclosureSummary } from "@/ui/Disclosure";
import { StatusBadge } from "@/ui/StatusBadge";
import { localizedValidationIssue, validationIssueLine } from "@/ui/errorMessages";

const blockerResolution = (code: string): string => {
  if (code === "unlinked-claim" || code === "pending-claim") {
    return "חזרו לעריכה וקשרו את הטענה לעובדה, צרו ממנה עובדה, או הסירו את הטענה; לאחר מכן הריצו אימות מחדש.";
  }
  return "חזרו לעריכה, תקנו את הבעיה המתוארת והריצו אימות מחדש. האישור נשאר חסום עד לאימות שעובר.";
};

/* Three counts, on one line rather than in three cards.

   They were stat tiles the height of a paragraph each, stacked above the issues that
   actually say what to fix - so a report with one blocker opened with three large cards
   carrying three numbers, and the blocker itself was below the fold. The numbers are a
   summary of the list under them, not findings of their own: a chip is the right size for
   a summary. The icons stay, so the three counts are still separable without colour
   (A.2). */
export const ValidationReportView = ({ report }: { report: ValidationReport }) => {
  const [warningsOpen, setWarningsOpen] = useState(false);
  const hard = report.issues.filter((issue) => issue.hard);
  const warnings = report.issues.filter((issue) => !issue.hard);
  const passedGroups = Object.values(report.groups).filter(Boolean).length;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2">
        <StatusBadge className="gap-1.5 px-2.5" icon={CircleCheck} tone="success">
          {passedGroups} קבוצות עברו
        </StatusBadge>
        {hard.length === 0 ? null : (
          <StatusBadge className="gap-1.5 px-2.5" icon={ShieldAlert} tone="blocker">
            {hard.length} חסימות
          </StatusBadge>
        )}
        {warnings.length === 0 ? null : (
          <StatusBadge className="gap-1.5 px-2.5" icon={TriangleAlert} tone="warning">
            {warnings.length} אזהרות
          </StatusBadge>
        )}
      </div>

      {/* Blockers in full: each is a thing to go and fix, and its resolution line is the
          only text on the screen that says how. */}
      {hard.map((issue) => (
        <Callout key={`${issue.code}:${issue.message}`} title="חסימת אימות" tone="blocker">
          <p dir={localizedValidationIssue(issue.code, issue.message) === issue.message ? "auto" : undefined}>
            {localizedValidationIssue(issue.code, issue.message)}
          </p>
          <p className="mt-2">{blockerResolution(issue.code)}</p>
        </Callout>
      ))}

      {/* Warnings block nothing, so they are folded away behind their own count rather
          than printing one full-width callout each above the approval control. A single
          warning is the common case and stays worth one line, so the fold opens for it
          too - closed, it is one row instead of one card. */}
      {warnings.length === 0 ? null : (
        <details
          className="rounded-control border border-cv-warning/25 bg-cv-warning-soft px-3 py-2"
          onToggle={(event) => setWarningsOpen(event.currentTarget.open)}
        >
          <DisclosureSummary className="text-support font-semibold text-cv-warning" open={warningsOpen}>
            {warnings.length} אזהרות שאינן חוסמות אישור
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

      {report.issues.length === 0 ? (
        <p className="text-support leading-6 text-cv-success">לא נמצאו חסימות או אזהרות.</p>
      ) : null}
    </div>
  );
};
