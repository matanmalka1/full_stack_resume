import type { ReactNode } from "react";
import { createPortal } from "react-dom";

import { PageHeading, type EyebrowTone } from "./PageHeading";
import { cx } from "./cx";
import { usePhoneBarSlot } from "./phoneBarSlot";
import { useIsPhone } from "./useIsPhone";

/* On a phone, a page whose title the top bar shows draws its commands in the bar's
   corner; anywhere else they stay on the heading row. One render either way, so a
   command is never in the document twice. */
const MastheadActions = ({ actions, inPhoneBar }: { actions: ReactNode; inPhoneBar: boolean }) => {
  const phone = useIsPhone();
  const slot = usePhoneBarSlot();
  return inPhoneBar && phone && slot !== null ? createPortal(actions, slot) : <>{actions}</>;
};

interface PageShellProps {
  actions?: ReactNode;
  children?: ReactNode;
  description?: ReactNode;
  eyebrow?: ReactNode;
  eyebrowTone?: EyebrowTone;
  /* Where the page sits in a longer piece of work, drawn above the masthead. The shell
     knows of no such progression, so the page supplies one where it has one and nothing
     where it does not. */
  landmark?: ReactNode;
  /* A block rendered after the masthead and `children`, at the section's own full
     measure. The landmark sits above the masthead rather than in a column beside it, so
     nothing is inset any more; this remains the place a step renders what must come
     after its body - the analysis step's two-column row and the commit bar after it. `children` still
     renders in the usual place; this is an addition, not a replacement. */
  afterBody?: ReactNode;
  /* "wide" is the shared outer measure (70rem), which suits listings and record views.
     "form" (55rem) is a shorter reading measure for a page whose whole body is one
     column of inputs or settings: a text field stretched across the full frame is harder
     to scan, not easier. "wizard" (51.25rem) is one step of a guided flow that asks one
     thing. Every measure is centred in the content column, as the design draws it. */
  measure?: "wide" | "wizard" | "form";
  /* How the masthead row stands below the large breakpoint. "hidden" keeps it in the
     document for assistive tech - the route heading the shell focuses must exist - but
     gives a record opened from a list the whole screen. "centered" centres it, for a page
     that is nothing but a statement and its way out. */
  phoneMasthead?: "visible" | "hidden" | "centered";
  /* For an area's own page, whose name the phone's top bar already shows: the heading
     stays for assistive tech but is not drawn twice on a phone. */
  titleInPhoneBar?: boolean;
  title: ReactNode;
}

/* Route pages share one plain outer measure. Keeping the masthead, body rhythm, and
   width here makes every route align with the application header; components that need
   a surface or a shorter reading measure provide it around their own content. */
export const PageShell = ({
  actions,
  afterBody,
  children,
  description,
  eyebrow,
  eyebrowTone,
  landmark,
  measure = "wide",
  phoneMasthead = "visible",
  title,
  titleInPhoneBar = false,
}: PageShellProps) => {
  return (
    <section
      aria-labelledby="route-heading"
      className={cx(
        "page-frame cv-page-enter",
        measure === "form" ? "[--page-measure:55rem]" : undefined,
        measure === "wizard" ? "[--page-measure:51.25rem]" : undefined,
      )}
    >
      <div>
        {landmark === undefined ? null : <aside className="mb-5 max-lg:mb-3">{landmark}</aside>}
        <div className="min-w-0">
          {/* The heading stands on the canvas without a rule under it: the design separates
              the masthead from the body by space alone. Actions sit on the heading's
              baseline row, at its far end. */}
          <div
            className={cx(
              "flex flex-wrap items-end justify-between gap-x-6 gap-y-3",
              /* Hidden, the row keeps its heading for assistive tech, but its commands go
                 with it entirely: a focusable control a sighted reader cannot see is a dead
                 stop in the tab order. */
              phoneMasthead === "hidden" && "max-lg:sr-only max-lg:[&_a]:hidden max-lg:[&_button]:hidden",
              phoneMasthead === "centered" && "max-lg:justify-center max-lg:text-center",
              /* Its heading drawn by the top bar and its commands moved into the bar's
                 corner, the row has nothing left to draw on a phone. */
              titleInPhoneBar && "max-lg:sr-only",
            )}
          >
            <div className="min-w-0">
              <PageHeading
                description={description}
                eyebrow={eyebrow}
                eyebrowTone={eyebrowTone}
                hiddenOnPhone={titleInPhoneBar}
                id="route-heading"
              >
                {title}
              </PageHeading>
            </div>
            {actions === undefined ? null : <MastheadActions actions={actions} inPhoneBar={titleInPhoneBar} />}
          </div>
          {children === undefined ? null : (
            <div className="mt-section-gap flex flex-col gap-section-gap">{children}</div>
          )}
        </div>
      </div>
      {afterBody === undefined ? null : <div className="mt-section-gap">{afterBody}</div>}
    </section>
  );
};
