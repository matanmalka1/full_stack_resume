import { useQuery } from "@tanstack/react-query";
import { Navigate, useLocation } from "react-router-dom";

import { ApiProblem } from "@/api/client";
import { Button } from "@/ui/Button";
import { Callout } from "@/ui/Callout";
import { applicationDetailQueryOptions } from "@/api/applications";
import { useRequiredParam } from "@/navigation/useRequiredParam";
import { preparationResumeDestinationFromDetail } from "@/features/preparation";
import { routePaths } from "@/navigation/routePaths";
import { LiveRegion } from "@/ui/LiveRegion";
import { PageShell } from "@/ui/PageShell";
import { QueryState } from "@/ui/QueryState";
import { Skeleton } from "@/ui/Skeleton";

/* The read before the redirect: one sentence over the shape of the step the reader is
   about to land on - the spine's segments, the step's opening banner and two cards under
   it - so the swap to that step reads as the page filling in rather than as one screen
   replacing another. */
const resumeLoading = (
  <div className="flex flex-col gap-4">
    <LiveRegion className="text-body text-cv-text-muted max-lg:text-support" visuallyHidden={false}>
      טוען את פרטי המועמדות…
    </LiveRegion>
    <div aria-hidden="true" className="flex flex-col gap-3">
      <div className="grid grid-cols-4 gap-1.5">
        {[0, 1, 2, 3].map((segment) => (
          <span className="h-1 rounded-pill bg-cv-border" key={segment} />
        ))}
      </div>
      <Skeleton className="block h-24 w-full" />
      {[0, 1].map((card) => (
        <div
          className="flex flex-col items-start gap-2.5 rounded-surface border border-cv-border bg-cv-surface p-4"
          key={card}
        >
          <Skeleton className="block h-3.5 w-3/5" />
          <Skeleton className="block h-2.5 w-full" />
          <Skeleton className="block h-2.5 w-4/5" />
        </div>
      ))}
    </div>
  </div>
);

/* An Application's own address. There is no screen for the record: it is resolved
   through the current projection and the reader lands on the step its CV is waiting on -
   the analysis, the editor or the ready document. The record's commands are in every
   step's ⋮ menu.

   A deleted Application stays reachable by ID (product-spec.md invariant #20) so its
   history is never orphaned, but it opens no step: it says it was deleted, and offers the
   way back to the library. */
export const ApplicationResumePage = () => {
  const applicationId = useRequiredParam("applicationId");
  const location = useLocation();
  const query = useQuery(applicationDetailQueryOptions(applicationId));

  /* The intake screen hands a new Application over in route state, with the analysis it
     queued: that wait is the analysis step's to report, so the news goes on there. */
  const routeState = location.state as { createdApplication?: unknown } | null;
  if (routeState?.createdApplication !== undefined) {
    return <Navigate replace state={location.state} to={routePaths.analysis(applicationId)} />;
  }

  const deleted = query.data?.application.deleted_at != null;
  if (query.data !== undefined && !query.isFetching && query.error === null && !deleted) {
    return <Navigate replace to={preparationResumeDestinationFromDetail(applicationId, query.data)} />;
  }

  if (deleted && query.data !== undefined) {
    return (
      <PageShell measure="wizard" title={query.data.application.target_role}>
        <Callout role="alert" title="המועמדות הזו נמחקה" tone="warning">
          המועמדות הוסרה מרשימת קורות החיים ואין לבצע עליה פעולות נוספות. נוסח המשרה, הניתוח ומסמך קורות החיים נשארים
          בדיוק כפי שהם.
        </Callout>
      </PageShell>
    );
  }

  return (
    /* This resolver belongs to the workflow geometry but does not claim a workflow stage:
       it only reads the projection and redirects to the screen that owns that stage. */
    <PageShell measure="wizard" title="ממשיך מהמקום שבו עצרת">
      <QueryState
        error={query.error}
        errorTitle="לא ניתן לטעון את פרטי המועמדות"
        loading={query.isPending || (query.data !== undefined && query.isFetching)}
        loadingState={resumeLoading}
      />
      {query.error === null || (query.error instanceof ApiProblem && query.error.problem.status === 404) ? null : (
        <Button
          onClick={() => {
            if (!query.isFetching) void query.refetch({ cancelRefetch: false });
          }}
          pending={query.isFetching}
          pendingLabel="בודק שוב…"
          variant="secondary"
        >
          ניסיון חוזר
        </Button>
      )}
    </PageShell>
  );
};
