import { ChevronDown } from "lucide-react";
import { useState } from "react";

import type { Requirement, RequirementCoverage, RequirementImportance } from "@/api/analyses";
import { cardClasses } from "@/ui/surface";
import { cx } from "@/ui/cx";
import { CoverageBadge, evidenceText, factActionFor, limitText } from "./RequirementsTable";

/* A gap the reader acts on first reads first: nothing behind it, then half covered, then
   undecided. Within each, what the posting demands before what it merely prefers. */
const gapOrder: Record<RequirementCoverage, number> = { unsupported: 0, partial: 1, unknown: 2, matched: 3 };
const importanceOrder: Record<RequirementImportance, number> = { mandatory: 0, unknown: 1, preferred: 2 };

const importanceTags: Record<RequirementImportance, string | null> = {
  mandatory: "חובה",
  preferred: "מועדפת",
  unknown: null,
};

const byGap = (left: Requirement, right: Requirement) =>
  gapOrder[left.coverage] - gapOrder[right.coverage] ||
  importanceOrder[left.importance] - importanceOrder[right.importance];

const GapRow = ({
  gapReason,
  profile,
  requirement,
}: {
  gapReason: string | undefined;
  profile: string | null;
  requirement: Requirement;
}) => {
  const tag = importanceTags[requirement.importance];
  const material = requirement.shortfallSeverity === "material";
  const limit = limitText(requirement, gapReason);
  const meta = [tag, material ? "פער מהותי" : null].filter((part) => part !== null).join(" · ");

  return (
    <li className="flex flex-col gap-1.5 border-t border-cv-hairline px-3.5 py-3">
      <div className="flex items-start justify-between gap-2.5">
        <bdi className="min-w-0 text-label leading-snug font-bold text-cv-text">{requirement.text}</bdi>
        <CoverageBadge coverage={requirement.coverage} icon />
      </div>
      {meta === "" ? null : <p className={cx("text-caption text-cv-text-muted", material && "font-bold")}>{meta}</p>}
      {limit === null ? null : (
        <p className="text-support leading-relaxed text-cv-text-muted">
          <bdi>{limit}</bdi>
        </p>
      )}
      {factActionFor(requirement, profile)}
    </li>
  );
};

/* The analysis' requirements on a phone, by what they ask of the reader rather than by
   the posting's importance: the ones still open first, each with why it is open and the
   way to answer it, and the covered ones folded into a single line under them - they ask
   nothing, and listing them in full pushed the gaps below the fold. Importance is a tag
   on the row instead of a filter, so no requirement is hidden behind a chip. */
export const PhoneRequirements = ({
  gapReasons,
  profile,
  requirements,
}: {
  gapReasons: ReadonlyMap<string, string>;
  profile: string | null;
  requirements: readonly Requirement[];
}) => {
  const [coveredOpen, setCoveredOpen] = useState(false);
  // oxlint-disable-next-line unicorn/no-array-sort
  const gaps = requirements.filter((requirement) => requirement.coverage !== "matched").sort(byGap);
  // oxlint-disable-next-line unicorn/no-array-sort
  const covered = requirements.filter((requirement) => requirement.coverage === "matched").sort(byGap);

  return (
    <div className="flex flex-col gap-3">
      {gaps.length === 0 ? null : (
        <section aria-labelledby="phone-gaps-heading" className={cardClasses("overflow-hidden")}>
          <h2 className="px-3.5 pt-3 pb-2.5 text-label font-extrabold text-cv-text" id="phone-gaps-heading">
            פערים לטיפול ({gaps.length})
          </h2>
          <ul>
            {gaps.map((requirement) => (
              <GapRow
                gapReason={gapReasons.get(requirement.requirementId)}
                key={requirement.requirementId}
                profile={profile}
                requirement={requirement}
              />
            ))}
          </ul>
        </section>
      )}

      {covered.length === 0 ? null : (
        <details
          className={cardClasses("overflow-hidden")}
          onToggle={(event) => setCoveredOpen(event.currentTarget.open)}
        >
          <summary className="flex min-h-12 cursor-pointer list-none items-center justify-between gap-2 px-3.5 text-label font-extrabold text-cv-text [&::-webkit-details-marker]:hidden">
            <span>דרישות מכוסות ({covered.length})</span>
            <ChevronDown
              aria-hidden="true"
              className={cx("size-icon-md transition-transform", coveredOpen && "rotate-180")}
            />
          </summary>
          <ul>
            {covered.map((requirement) => {
              const evidence = evidenceText(requirement);
              const tag = importanceTags[requirement.importance];
              return (
                <li
                  className="flex flex-col gap-0.5 border-t border-cv-hairline px-3.5 py-2.5"
                  key={requirement.requirementId}
                >
                  <bdi className="text-label leading-snug text-cv-text">{requirement.text}</bdi>
                  <p className="text-caption text-cv-text-muted">
                    {[tag, evidence].filter((part) => part !== null).join(" · ")}
                  </p>
                </li>
              );
            })}
          </ul>
        </details>
      )}
    </div>
  );
};
