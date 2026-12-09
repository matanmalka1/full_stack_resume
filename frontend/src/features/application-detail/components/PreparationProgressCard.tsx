import { Check } from "lucide-react";
import { Link } from "react-router-dom";

import type { ApplicationDetail } from "@/api/contracts";
import { cx } from "@/ui/cx";
import { cardClasses } from "@/ui/surface";
import { type PreparationRowState, preparationProgress } from "../model/applicationHub";

const markClasses: Record<PreparationRowState, string> = {
  done: "bg-cv-accent text-cv-on-accent",
  current: "border-2 border-cv-accent",
  upcoming: "border-2 border-cv-border-strong",
};

const stateWords: Record<PreparationRowState, string> = {
  done: "הושלם",
  current: "השלב הנוכחי",
  upcoming: "בהמשך",
};

/* The steps side by side as tiles - done ones filled, the open one outlined, the ones
   ahead drawn dashed. */
const itemClasses: Record<PreparationRowState, string> = {
  done: "bg-cv-canvas text-cv-text-muted",
  current: "border-2 border-cv-accent font-bold text-cv-text",
  upcoming: "border border-dashed border-cv-border-soft text-cv-text-muted",
};

/* The hub's account of its CV: five steps, each done, current or ahead, and the way to the
   screen each is worked on wherever that screen has something to show. The whole tile is
   the link.

   A wide screen only. A phone draws one row of steps per screen - the stage rail above
   this card, in the shared stepper - and its pinned command says what comes next, so a
   second list of the same work would be a second design for one thing. */
export const PreparationProgressCard = ({ detail }: { detail: ApplicationDetail }) => {
  const { position, rows, total } = preparationProgress(detail);

  return (
    <section
      aria-labelledby="preparation-progress-heading"
      className={cardClasses("flex flex-col gap-3.5 p-5 max-lg:hidden")}
    >
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-body font-extrabold text-cv-text" id="preparation-progress-heading">
          הכנת קורות החיים
        </h2>
        <span className="rounded-pill bg-cv-surface-muted px-2.5 py-0.5 text-caption font-bold text-cv-text tabular-nums">
          <span className="sr-only">שלב </span>
          <span dir="ltr">{`${position}/${total}`}</span>
        </span>
      </div>
      <ol className="grid grid-cols-5 gap-2">
        {rows.map((row) => {
          const content = (
            <>
              <span
                aria-hidden="true"
                className={cx("flex size-5 shrink-0 items-center justify-center rounded-pill", markClasses[row.state])}
              >
                {row.state === "done" ? (
                  <Check className="size-icon-sm [stroke-width:var(--stroke-icon-strong)]" />
                ) : null}
                {row.state === "current" ? <span className="size-2 rounded-pill bg-cv-accent" /> : null}
              </span>
              <span className="min-w-0 flex-1">
                {row.label}
                <span className="sr-only">{`, ${stateWords[row.state]}`}</span>
              </span>
            </>
          );
          const shape = cx(
            "flex min-h-16 flex-col items-start gap-1 rounded-control px-3 py-2.5 text-support",
            itemClasses[row.state],
          );

          return (
            <li aria-current={row.state === "current" ? "step" : undefined} key={row.key}>
              {row.href === null ? (
                <div className={shape}>{content}</div>
              ) : (
                <Link className={cx(shape, "transition-colors hover:text-cv-text")} to={row.href}>
                  {content}
                </Link>
              )}
            </li>
          );
        })}
      </ol>
    </section>
  );
};
