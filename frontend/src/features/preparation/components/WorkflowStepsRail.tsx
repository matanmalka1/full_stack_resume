import { Fragment } from "react";

import { Check } from "lucide-react";
import { Link } from "react-router-dom";

import { cx } from "@/ui/cx";
import { useIsPhone } from "@/ui/useIsPhone";

type WorkflowStepState = "complete" | "current" | "upcoming";

export interface WorkflowStep {
  here?: boolean;
  href?: string;
  label: string;
  /* One word for the phone's bar; the full label when absent. */
  short?: string;
  state: WorkflowStepState;
}

interface WorkflowStepsRailProps {
  label: string;
  steps: WorkflowStep[];
}

const stepMarkClasses: Record<WorkflowStepState, string> = {
  complete: "bg-cv-accent text-cv-on-accent",
  current: "bg-cv-accent text-cv-on-accent",
  upcoming: "border-[1.5px] border-cv-border-strong text-cv-text-muted",
};

const stepLabelClasses: Record<WorkflowStepState, string> = {
  complete: "text-cv-text-muted",
  current: "font-extrabold text-cv-text",
  upcoming: "text-cv-text-muted",
};

/* One step: a mark and its label. The mark carries the state in its shape - a tick for a
   step behind the work, a filled number for the open one, an outlined number ahead - and
   the label in its weight, so colour is never the only signal (A.2). */
const StepBody = ({ index, step }: { index: number; step: WorkflowStep }) => (
  <span className={cx("flex items-center gap-2 text-label whitespace-nowrap", stepLabelClasses[step.state])}>
    <span
      aria-hidden="true"
      className={cx(
        "flex size-6 shrink-0 items-center justify-center rounded-pill text-caption font-bold",
        stepMarkClasses[step.state],
      )}
    >
      {step.state === "complete" ? <Check className="size-3.25 [stroke-width:var(--stroke-icon-strong)]" /> : index + 1}
    </span>
    {step.label}
  </span>
);

/* The workflow's route-level axis, drawn the two ways the design draws it.

   From the large breakpoint it is one row of marks in a card under the step's heading,
   joined by connectors that are solid as far as the work has come. On a phone it is a
   bar of one cell per stage under the header - a segment filled as far as the work has
   come over the stage's short name - and every stage that has somewhere to go is a link,
   so a phone moves between steps as directly as a wide screen does. */
export const WorkflowStepsRail = ({ label, steps }: WorkflowStepsRailProps) => {
  /* One list per width, not both with one hidden: each step's link would be in the
     document twice. */
  const isPhone = useIsPhone();
  const current = steps.find((step) => step.state === "current");
  const position = current === undefined ? null : steps.indexOf(current) + 1;
  const completed = current === undefined && steps.length > 0 && steps.every((step) => step.state === "complete");
  const here = steps.find((step) => step.here === true);
  const hereIndex = steps.findIndex((step) => step.here === true);
  const elsewhere = here !== undefined && here !== current;

  const spoken = completed
    ? `הושלם, ${steps.length} מתוך ${steps.length}`
    : position === null
      ? null
      : `שלב ${position} מתוך ${steps.length}, ${current?.label}`;

  const description =
    spoken === null
      ? here === undefined
        ? label
        : `${label}: העמוד הפתוח ${here.label}`
      : `${label}: ${spoken}${elsewhere ? `. העמוד הפתוח: ${here.label}` : ""}`;

  const navigable = steps.some((step) => step.href !== undefined);

  const content = (
    <>
      {/* The phone's bar: one cell per stage sharing the width, each a segment filled as
          far as the work has come over the stage's one-word name. A stage with somewhere
          to go is a 44px target, so a thumb moves between steps without going back to the
          Application first. The open page is the cell drawn on a card of its own. */}
      {isPhone ? (
        <ol className="grid auto-cols-fr grid-flow-col gap-1.5">
          {steps.map((step, index) => {
            const cell = (
              <span className="flex flex-col gap-1.5">
                <span
                  aria-hidden="true"
                  className={cx("h-1 rounded-pill", step.state === "upcoming" ? "bg-cv-border" : "bg-cv-accent")}
                />
                <span
                  className={cx(
                    "flex items-center justify-center gap-1 truncate text-caption",
                    step.state === "current" ? "font-extrabold text-cv-text" : "font-medium text-cv-text-muted",
                    step.href !== undefined && step.state !== "current" && "text-cv-text",
                  )}
                >
                  {step.state === "complete" ? (
                    <Check aria-hidden="true" className="size-3.5 shrink-0 [stroke-width:var(--stroke-icon-strong)]" />
                  ) : null}
                  <span className="truncate">{step.short ?? step.label}</span>
                </span>
              </span>
            );
            const shape = cx(
              "flex min-h-11 flex-col justify-center rounded-item px-1 py-1",
              step.here === true && "bg-cv-surface ring-1 ring-cv-hairline",
            );
            return (
              <li aria-current={step.state === "current" ? "step" : undefined} key={step.label}>
                {step.href === undefined ? (
                  <span
                    aria-label={`${step.label}${step.state === "upcoming" ? ", עדיין לא זמין" : ""}`}
                    className={shape}
                  >
                    {cell}
                  </span>
                ) : (
                  <Link
                    aria-label={`${hereIndex !== -1 && index < hereIndex ? "חזרה" : "מעבר"} לשלב ${step.label}`}
                    className={cx(shape, "transition-colors active:bg-cv-surface-muted")}
                    to={step.href}
                  >
                    {cell}
                  </Link>
                )}
              </li>
            );
          })}
        </ol>
      ) : (
        <ol className="flex items-center gap-2.5">
          {steps.map((step, index) => {
            const next = steps[index + 1];
            return (
              <Fragment key={step.label}>
                <li aria-current={step.state === "current" ? "step" : undefined} className="flex shrink-0">
                  {step.href === undefined ? (
                    <StepBody index={index} step={step} />
                  ) : (
                    <Link
                      aria-label={
                        completed && index === steps.length - 1
                          ? `פתיחת שלב ${step.label}`
                          : `${hereIndex !== -1 && index < hereIndex ? "חזרה" : "מעבר"} לשלב ${step.label}`
                      }
                      className="-m-1.5 flex min-h-11 items-center rounded-item p-1.5 transition-colors hover:bg-cv-surface-muted"
                      to={step.href}
                    >
                      <StepBody index={index} step={step} />
                    </Link>
                  )}
                </li>
                {next === undefined ? null : (
                  <li
                    aria-hidden="true"
                    className={cx("h-0.5 min-w-3 flex-1", next.state === "upcoming" ? "bg-cv-border" : "bg-cv-accent")}
                  />
                )}
              </Fragment>
            );
          })}
        </ol>
      )}
    </>
  );

  const frame = "lg:rounded-surface lg:border lg:border-cv-hairline lg:bg-cv-surface lg:px-4.5 lg:py-3.5";

  if (!navigable) {
    return (
      // The rail's real elements are hidden; role="img" presents the composite as one
      // image for assistive tech, which `<img>` (a void element) cannot do.
      // oxlint-disable-next-line jsx-a11y/prefer-tag-over-role
      <div aria-label={description} className={frame} role="img">
        <div aria-hidden="true">{content}</div>
      </div>
    );
  }

  return (
    <nav aria-label={description} className={frame}>
      {content}
    </nav>
  );
};
