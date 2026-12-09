import type { ReactNode } from "react";

import type { PreparationState } from "@/api/contracts";
import { Dialog } from "@/ui/Dialog";
import { InitialTile } from "@/ui/InitialTile";
import { formatDateTime } from "@/utils/formatDateTime";
import { fitLevelLabel } from "../model/analysisLabels";
import { preparationStateLabels } from "../model/preparationLabels";

/* The fit the analysis found, in words; an application not analysed yet says so rather
   than showing an empty value. */
const fitText = (fitLevel: string | null | undefined): string =>
  fitLevel == null ? "טרם נותחה" : fitLevelLabel(fitLevel);

/* What the sheet reads off the Application's projection. */
interface ApplicationDetailsSummary {
  company: string;
  created_at: string;
  fit_level?: string | null;
  notes: string;
  preparation_state: PreparationState;
  target_role: string;
}

interface ApplicationDetailsSheetProps {
  application: ApplicationDetailsSummary | null;
  onClose: () => void;
}

const Fact = ({ label, children }: { label: string; children: ReactNode }) => (
  <div className="flex min-w-0 flex-col gap-1 rounded-control border border-cv-hairline bg-cv-canvas px-3.5 py-3">
    <dt className="text-support text-cv-text-muted">{label}</dt>
    <dd className="m-0 text-body font-bold text-cv-text">{children}</dd>
  </div>
);

const Block = ({ label, children }: { label: string; children: ReactNode }) => (
  <section aria-label={label} className="rounded-surface border border-cv-hairline px-4 py-3.5">
    <p className="mb-1.5 text-support font-bold text-cv-text-muted">{label}</p>
    {children}
  </section>
);

/* One Application at a glance: who, its states as tiles, when it was saved and the
   reader's notes. Opened from the record's menu on the step the reader is on, so it
   carries no command of its own: closing it returns to that step. */
export const ApplicationDetailsSheet = ({ application, onClose }: ApplicationDetailsSheetProps) => {
  if (application === null) return null;

  return (
    <Dialog
      headingId="application-details-heading"
      onClose={onClose}
      open
      title={
        <span className="flex items-center gap-3.5">
          <InitialTile name={application.company} />
          <span className="flex min-w-0 flex-col">
            <span className="text-caption font-bold text-cv-text-muted">
              פרטי משרה<span className="sr-only">:</span>
            </span>{" "}
            <span className="truncate" dir="auto">
              {application.target_role}
            </span>{" "}
            <span className="truncate text-label font-normal text-cv-text-muted" dir="auto">
              {application.company}
            </span>
          </span>
        </span>
      }
    >
      <div className="flex flex-col gap-4">
        <dl className="m-0 grid grid-cols-2 gap-2.5">
          <Fact label="הכנת קו״ח">{preparationStateLabels[application.preparation_state]}</Fact>
          <Fact label="ציון התאמה">{fitText(application.fit_level)}</Fact>
          <Fact label="נקלטה">{formatDateTime(application.created_at, "date")}</Fact>
        </dl>

        {application.notes.trim() === "" ? null : (
          <Block label="הערות">
            <p className="text-body leading-relaxed whitespace-pre-wrap text-cv-text" dir="auto">
              {application.notes}
            </p>
          </Block>
        )}
      </div>
    </Dialog>
  );
};
