import { LoaderCircle } from "lucide-react";
import { type ReactNode, useState } from "react";

import type { GapInterviewTurn, GapQuestion, GapQuestionSet } from "@/api/contracts";
import { Button } from "@/ui/Button";
import { Callout } from "@/ui/Callout";
import { cx } from "@/ui/cx";
import { DisclosureSummary } from "@/ui/Disclosure";
import { ErrorCallout } from "@/ui/ErrorCallout";
import { Field } from "@/ui/Field";
import { Textarea } from "@/ui/Input";
import { StatusBadge } from "@/ui/StatusBadge";
import { cardClasses } from "@/ui/surface";
import { useAnswerGapQuestion, useSkipGapQuestion } from "../../../api/gapQuestions";
import { coverageLabels, coverageTones } from "../../../model/analysisLabels";
import {
  GAP_ANSWER_MAX_LENGTH,
  type GapDraftFailure,
  gapQuestionView,
  importanceLabels,
} from "../../../model/gapQuestions";
import { GapFactPanel, type GapFactUseTarget } from "./GapFactPanel";

const DraftFailure = ({ failure }: { failure: GapDraftFailure }) => (
  <Callout role="alert" title="התשובות לא הפכו לעובדה" tone="warning">
    {failure.wording ? (
      <>
        <p>הניסוח שהוצע הוסיף פרטים שלא הופיעו בתשובות, ולכן לא נשמר דבר.</p>
        {failure.unsupported.length === 0 ? null : (
          <p className="mt-1">
            פרטים שלא הופיעו בתשובות:{" "}
            {failure.unsupported.map((term, index) => (
              <span key={term}>
                {index === 0 ? null : ", "}
                <bdi className="font-semibold">{term}</bdi>
              </span>
            ))}
          </p>
        )}
        <p className="mt-1">אפשר להשלים תשובה, במילים שלך ועם הפרטים שנכונים לגביך.</p>
      </>
    ) : (
      <p>התשובה לא עובדה ולא נשמר דבר. אפשר לשלוח אותה שוב.</p>
    )}
  </Callout>
);

type Experience = NonNullable<GapQuestion["experience"]>;

/* One region of the card. Every part of the interview has its own - the requirement, the
   conversation so far, the question being asked, the answer, the commands - each across
   the card's full width and set off from the one above by a hairline, so on a phone the
   reader always knows which part they are looking at. */
const Zone = ({ children, className, muted = false }: { children: ReactNode; className?: string; muted?: boolean }) => (
  <div
    className={cx(
      "flex flex-col gap-2.5 border-t border-cv-hairline px-4 py-3.5 max-lg:px-3.5",
      muted && "bg-cv-surface-muted",
      className,
    )}
  >
    {children}
  </div>
);

/* A zone's small heading: what this part of the card is, in a word or two. */
const ZoneLabel = ({ children, end }: { children: ReactNode; end?: ReactNode }) => (
  <div className="flex items-center justify-between gap-2">
    <p className="text-caption font-bold text-cv-text-muted">{children}</p>
    {end === undefined ? null : <span className="text-caption text-cv-text-muted">{end}</span>}
  </div>
);

const TurnItem = ({ turn }: { turn: GapInterviewTurn }) => (
  <li className="flex flex-col gap-1">
    <p className="text-caption leading-5 text-cv-text-muted" dir="auto">
      {turn.question}
    </p>
    <p className="text-label leading-relaxed text-cv-text" dir="auto">
      {turn.answer}
    </p>
  </li>
);

const turnKey = (turn: GapInterviewTurn) => `${turn.question}\u0000${turn.answer}`;

/* The conversation so far. Only the newest answer stays in view - it is what the next
   question follows from - and the earlier ones fold behind one line, so a long interview
   does not push the question being asked off a phone's screen. A finished interview folds
   whole: the fact it became is what the card is about now. */
const Transcript = ({ turns, folded }: { turns: GapInterviewTurn[]; folded: boolean }) => {
  const [open, setOpen] = useState(false);
  if (turns.length === 0) return null;
  const earlier = folded ? turns : turns.slice(0, -1);
  const newest = folded ? [] : turns.slice(-1);
  return (
    <Zone muted>
      <ZoneLabel>{folded ? "התשובות שלך" : "השיחה עד כה"}</ZoneLabel>
      {earlier.length === 0 ? null : (
        <details onToggle={(event) => setOpen(event.currentTarget.open)} open={open}>
          <DisclosureSummary className="min-h-9 text-label font-semibold text-cv-text-muted" open={open}>
            {folded
              ? `הצגת ${turns.length === 1 ? "התשובה" : `${turns.length} התשובות`}`
              : `${earlier.length === 1 ? "תשובה קודמת" : `${earlier.length} תשובות קודמות`}`}
          </DisclosureSummary>
          <ol className="mt-2 flex flex-col gap-3">
            {earlier.map((turn) => (
              <TurnItem key={turnKey(turn)} turn={turn} />
            ))}
          </ol>
        </details>
      )}
      {newest.length === 0 ? null : (
        <ol aria-label="התשובה האחרונה" className="flex flex-col gap-3">
          {newest.map((turn) => (
            <TurnItem key={turnKey(turn)} turn={turn} />
          ))}
        </ol>
      )}
    </Zone>
  );
};

const stateWords = {
  drafting: "בעבודה",
  answered: "נוסחה עובדה",
  skipped: "דולג",
} as const;

/* One unmet requirement, and a short interview about it. The reader first says whether
   they have such experience at all - none is a skip - then answers in their own words,
   and the AI asks follow-up questions until it can word one fact from the answers alone
   (§9.1). The reader may ask for the fact at any turn after the first. The outcome, a
   fact or a skip, is final; a draft the engine refused leaves the interview open.

   The requirement names the card: it is what the reader is being asked about, and it is
   the same at every turn, while the question changes. */
export const GapQuestionCard = ({
  applicationId,
  language,
  question,
  useTarget,
}: {
  applicationId: string;
  language: GapQuestionSet["language"];
  question: GapQuestion;
  useTarget: GapFactUseTarget | null;
}) => {
  const view = gapQuestionView(question);
  const [answer, setAnswer] = useState("");
  const [experience, setExperience] = useState<Experience | null>(null);
  const answering = useAnswerGapQuestion(applicationId, question.id, question.draft_operation?.id ?? null);
  const skipping = useSkipGapQuestion(applicationId, question.id);
  const headingId = `gap-question-${question.id}`;
  const trimmed = answer.trim();
  const started = question.turns.length > 0;
  /* A turn on record took the typed answer with it: the box starts empty for the next
     question. A turn that failed leaves it as typed, to send again. */
  const [seenTurns, setSeenTurns] = useState(question.turns.length);
  if (seenTurns !== question.turns.length) {
    setSeenTurns(question.turns.length);
    setAnswer("");
  }
  /* An answer recorded before interviews had turns reads as the one turn it was. */
  const transcript =
    !started && question.answer != null && question.answer !== ""
      ? [{ question: question.question, answer: question.answer }]
      : question.turns;
  const send = (finish: boolean) => answering.mutate({ answer: trimmed, finish, ...(started ? {} : { experience }) });
  const choosing = view.kind === "open" && !started && experience === null;
  const busy = answering.isPending || skipping.isPending;

  return (
    <article aria-labelledby={headingId} className={cardClasses("flex flex-col overflow-hidden")}>
      <header className="flex flex-col gap-2 px-4 py-3.5 max-lg:px-3.5">
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge tone={coverageTones[question.coverage]}>{coverageLabels[question.coverage]}</StatusBadge>
          <span className="text-caption font-bold text-cv-text-muted">
            דרישה {importanceLabels[question.importance]}
          </span>
          {view.kind === "open" ? null : (
            <span className="ms-auto text-caption font-bold text-cv-text-muted">{stateWords[view.kind]}</span>
          )}
        </div>
        <h3 className="text-body leading-snug font-bold text-cv-text" dir="auto" id={headingId}>
          {question.requirement_text}
        </h3>
      </header>

      {view.kind === "skipped" ? null : <Transcript folded={view.kind === "answered"} turns={transcript} />}

      {choosing ? (
        <>
          <Zone>
            <ZoneLabel>שאלה</ZoneLabel>
            <p className="text-body leading-snug font-semibold text-cv-text" dir="auto">
              {question.question}
            </p>
          </Zone>
          <Zone>
            <ZoneLabel>יש לך ניסיון כזה?</ZoneLabel>
            <div className="grid grid-cols-3 gap-2 lg:flex lg:flex-wrap">
              <Button onClick={() => setExperience("yes")} size="default" variant="secondary">
                כן
              </Button>
              <Button onClick={() => setExperience("partial")} size="default" variant="secondary">
                חלקית
              </Button>
              <Button onClick={() => skipping.mutate()} pending={skipping.isPending} size="default" variant="secondary">
                אין לי
              </Button>
            </div>
            {skipping.error === null ? null : (
              <ErrorCallout error={skipping.error} fallbackDetail="אפשר לנסות שוב." title="הבחירה לא נשמרה" />
            )}
          </Zone>
        </>
      ) : view.kind === "open" ? (
        <form
          className="flex flex-col"
          onSubmit={(event) => {
            event.preventDefault();
            if (trimmed !== "") send(false);
          }}
        >
          <Zone>
            <ZoneLabel end={started ? `עד ${question.answers_left} תשובות נוספות` : undefined}>
              {started ? "שאלת המשך" : "שאלה"}
            </ZoneLabel>
            <p className="text-body leading-snug font-semibold text-cv-text" dir="auto">
              {started ? question.current_question : question.question}
            </p>
            {view.failure === null ? null : <DraftFailure failure={view.failure} />}
            <Field hint="רק מה שקרה באמת, במילים שלך." label="התשובה שלך">
              {(control) => (
                <Textarea
                  {...control}
                  dir="auto"
                  maxLength={GAP_ANSWER_MAX_LENGTH}
                  onChange={(event) => setAnswer(event.target.value)}
                  rows={3}
                  value={answer}
                />
              )}
            </Field>
          </Zone>
          <Zone className="gap-2">
            {/* A phone stacks the commands, send first and full width under the thumb; a
                wide screen sets them in one row. */}
            <div className="flex flex-col gap-2 lg:flex-row lg:flex-wrap lg:items-center">
              <Button
                className="max-lg:w-full"
                disabled={trimmed === "" || skipping.isPending}
                pending={answering.isPending && !answering.variables?.finish}
                pendingLabel="שולח…"
                size="default"
                type="submit"
              >
                שליחה
              </Button>
              <div className={cx("grid gap-2 lg:flex lg:flex-wrap", started ? "grid-cols-2" : "grid-cols-1")}>
                {started ? (
                  <Button
                    disabled={busy}
                    onClick={() => send(true)}
                    pending={answering.isPending && answering.variables?.finish === true}
                    pendingLabel="שולח…"
                    variant="secondary"
                  >
                    נסחו עובדה עכשיו
                  </Button>
                ) : null}
                <Button
                  disabled={answering.isPending}
                  onClick={() => skipping.mutate()}
                  pending={skipping.isPending}
                  variant="quiet"
                >
                  דילוג על הדרישה
                </Button>
              </div>
            </div>
            {answering.error === null && skipping.error === null ? null : (
              <ErrorCallout
                error={answering.error ?? skipping.error}
                fallbackDetail="התשובה נשארה בטופס. אפשר לנסות שוב."
                title={answering.error === null ? "הדילוג לא נשמר" : "התשובה לא נשלחה"}
              />
            )}
          </Zone>
        </form>
      ) : view.kind === "drafting" ? (
        <Zone>
          <output className="flex items-center gap-2 text-support text-cv-text-muted">
            <LoaderCircle aria-hidden="true" className="size-icon-md shrink-0 animate-spin" />
            קוראים את התשובה שלך…
          </output>
        </Zone>
      ) : view.kind === "skipped" ? null : view.fact === null ? null : (
        <Zone>
          <GapFactPanel applicationId={applicationId} fact={view.fact} language={language} useTarget={useTarget} />
        </Zone>
      )}
    </article>
  );
};
