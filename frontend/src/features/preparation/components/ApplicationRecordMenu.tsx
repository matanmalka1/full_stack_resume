import { useState } from "react";
import { useNavigate } from "react-router-dom";

import type { ApplicationDetail } from "@/api/contracts";
import { DeleteApplicationDialog } from "@/features/application-detail";
import { routePaths } from "@/navigation/routePaths";
import { ErrorCallout } from "@/ui/ErrorCallout";
import { showToast } from "@/ui/toast";
import { useIsPhone } from "@/ui/useIsPhone";
import { useApplicationRecordMutations } from "../api/applicationRecord";
import { ApplicationActionsMenu } from "./ApplicationActionsMenu";
import { ApplicationDetailsSheet } from "./ApplicationDetailsSheet";
import { JobPostingDialog } from "./JobPostingDialog";

type RecordDialog = "details" | "posting" | "delete";

/* The Application's own commands - its details, the posting it was saved with, and
   deleting it - behind the ⋮ on the heading row of every step. There is no screen for the
   record itself: a job opens on the step its CV waits on, and the record is managed from
   there. A deleted record offers nothing, and a record still loading draws nothing. */
export const ApplicationRecordMenu = ({ detail }: { detail: ApplicationDetail | undefined }) => {
  const isPhone = useIsPhone();
  const navigate = useNavigate();
  const [dialog, setDialog] = useState<RecordDialog | null>(null);
  const applicationId = detail?.application.id ?? "";
  const { deleteMutation } = useApplicationRecordMutations(applicationId, {
    onDeleted: () => void navigate(routePaths.home()),
  });

  if (detail === undefined || detail.application.deleted_at != null) return null;
  const { application } = detail;
  const open = (which: RecordDialog) => () => setDialog(which);

  return (
    <>
      <ApplicationActionsMenu
        company={application.company}
        onDelete={open("delete")}
        onDetails={open("details")}
        onEditPosting={open("posting")}
        placement={isPhone ? "phone" : "desktop"}
      />
      {deleteMutation.error === null ? null : (
        <ErrorCallout
          className="basis-full"
          error={deleteMutation.error}
          fallbackDetail="אפשר לנסות שוב."
          title="המועמדות לא נמחקה"
        />
      )}
      <ApplicationDetailsSheet
        application={dialog === "details" ? { ...application, preparation_state: detail.preparation_state } : null}
        onClose={() => setDialog(null)}
      />
      {dialog === "posting" ? (
        <JobPostingDialog
          detail={detail}
          onClose={() => setDialog(null)}
          onSaved={() => {
            setDialog(null);
            showToast({
              body: "הניתוח הקודם נעשה על הנוסח הקודם ואינו פעיל יותר, ולכן יש להריץ ניתוח מחדש.",
              title: "נוסח המשרה עודכן",
            });
          }}
        />
      ) : null}
      <DeleteApplicationDialog
        application={dialog === "delete" ? application : null}
        onCancel={() => setDialog(null)}
        onConfirm={() => deleteMutation.mutate(undefined, { onSettled: () => setDialog(null) })}
        pending={deleteMutation.isPending}
      />
    </>
  );
};
