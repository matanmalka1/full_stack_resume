import { Check, X } from "lucide-react";
import { Fragment, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { cx } from "./cx";

export type StepperState = "complete" | "current" | "failed" | "upcoming";

export interface StepperStep {
  /* The link's accessible name, where the step is a link. */
  linkLabel?: string | undefined;
  href?: string | undefined;
  label: string;
  /* A line under the open step's word - how long a run has been on it. */
  note?: ReactNode;
  /* The number its mark carries while it is not done; its position when absent. */
  number?: number;
  /* The word below the large breakpoint; the label when absent. */
  short?: string | undefined;
  state: StepperState;
}

const markClasses: Record<StepperState, string> = {
  complete: "bg-cv-accent text-cv-on-accent",
  current: "bg-cv-accent text-cv-on-accent",
  failed: "bg-cv-accent text-cv-on-accent",
  upcoming: "border-[1.5px] border-cv-border-strong",
};

const StepBody = ({ noted, position, step }: { noted: boolean; position: number; step: StepperStep }) => {
  const strong = step.state === "current" || step.state === "failed";
  return (
    <span
      className={cx(
        "flex items-center gap-2 whitespace-nowrap max-lg:gap-1.5",
        noted && "max-[24rem]:gap-1",
        strong ? "font-bold text-cv-text" : "text-cv-text-muted",
      )}
    >
      <span
        aria-hidden="true"
        className={cx(
          "flex size-6 shrink-0 items-center justify-center rounded-pill text-caption max-lg:size-5.5",
          markClasses[step.state],
        )}
      >
        {step.state === "complete" ? (
          <Check className="size-3.25 [stroke-width:var(--stroke-icon-strong)] max-lg:size-3" />
        ) : step.state === "failed" ? (
          <X className="size-3.25 [stroke-width:var(--stroke-icon-strong)] max-lg:size-3" />
        ) : (
          (step.number ?? position)
        )}
      </span>
      <span className="relative flex min-w-0 flex-col">
        {step.short === undefined || step.short === step.label ? (
          <span>{step.label}</span>
        ) : (
          <>
            <span className="max-lg:hidden">{step.label}</span>
            <span className="lg:hidden">{step.short}</span>
          </>
        )}
        {step.note === undefined ? null : (
          /* Hung under the word rather than set beside it in the row: the steps keep the
             widths of their words, and a phone's four of them stay on one line. */
          <span className="absolute start-0 top-full mt-0.5 text-caption font-medium whitespace-nowrap text-cv-text-muted">
            {step.note}
          </span>
        )}
      </span>
    </span>
  );
};

/* The one way the product draws a row of steps on a phone - the New Job screen's: a
   numbered mark and a word per step, joined by hairlines. The mark carries the state in its
   shape - a tick for a step behind the work, a cross for the one a run stopped on, a filled
   number for the open one, an outlined number ahead - and the word in its weight, so
   colour is never the only signal (A.2).

   The list is the caller's to name: `aria-label` for a list read as one, or `aria-hidden`
   where the heading beside it already says which step this is. */
export const Stepper = ({
  "aria-hidden": ariaHidden,
  "aria-label": ariaLabel,
  className,
  steps,
}: {
  "aria-hidden"?: boolean;
  "aria-label"?: string;
  className?: string;
  steps: StepperStep[];
}) => {
  /* A row with a note - a run's elapsed time - needs the room under its words, and on a
     narrow phone a little less space between its steps; a row without one is unchanged. */
  const noted = steps.some((step) => step.note !== undefined);
  return (
    <ol
      aria-hidden={ariaHidden}
      aria-label={ariaLabel}
      className={cx(
        "flex items-center gap-2.5 text-label max-lg:text-support",
        noted ? "pb-5 max-lg:gap-1.5 max-[24rem]:gap-1" : "max-lg:gap-2",
        className,
      )}
    >
      {steps.map((step, index) => (
        <Fragment key={step.label}>
          {index === 0 ? null : (
            <li
              aria-hidden="true"
              className={cx("h-px flex-1 bg-cv-border-soft", noted ? "min-w-3 max-lg:min-w-2" : "min-w-3")}
            />
          )}
          <li
            aria-current={step.state === "current" || step.state === "failed" ? "step" : undefined}
            className="flex shrink-0"
          >
            {step.href === undefined ? (
              <StepBody noted={noted} position={index + 1} step={step} />
            ) : (
              <Link
                aria-label={step.linkLabel}
                className="-m-1.5 flex min-h-11 items-center rounded-item p-1.5 transition-colors hover:bg-cv-surface-muted active:bg-cv-surface-muted"
                to={step.href}
              >
                <StepBody noted={noted} position={index + 1} step={step} />
              </Link>
            )}
          </li>
        </Fragment>
      ))}
    </ol>
  );
};
