import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  ArrowUpLeft,
  BookOpen,
  ChevronLeft,
  ChevronRight,
  Download,
  FileText,
  PencilLine,
  Plus,
  Trash2,
} from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { applicationListQueryOptions, deleteApplication, invalidateApplicationViews } from "@/api/applications";
import type { ApplicationListItem } from "@/api/contracts";
import { documentPdfHref, documentPreviewSrc } from "@/api/documents";
import { DeleteApplicationDialog } from "@/features/application-detail";
import { routePaths } from "@/navigation/routePaths";
import { buttonClasses } from "@/ui/Button";
import { cx } from "@/ui/cx";
import { DocumentFrame } from "@/ui/DocumentFrame";
import { EmptyState } from "@/ui/EmptyState";
import { SearchInput } from "@/ui/Input";
import { ListCard, ListRow } from "@/ui/ListCard";
import { LiveRegion } from "@/ui/LiveRegion";
import { PageShell } from "@/ui/PageShell";
import { PhonePinned } from "@/ui/PhonePinned";
import { QueryState } from "@/ui/QueryState";
import { Skeleton } from "@/ui/Skeleton";
import { StatusBadge } from "@/ui/StatusBadge";
import { useIsPhone } from "@/ui/useIsPhone";
import { applicationAttention } from "../model/resumePresentation";

/* Every Application, newest first, in the endpoint's largest page; a list past the
   server's own bound is far beyond the product's scale. The list column pages it on the
   client, so the column stays the length of a screen rather than of the whole library. */
const listQuery = { sort: "updated" as const, limit: 200 };
const ROWS_PER_PAGE = 20;

const resumesLoading = (
  <div className="flex flex-col gap-3">
    <LiveRegion>טוען את קורות החיים…</LiveRegion>
    <Skeleton className="block h-14 w-full" />
    <Skeleton className="block h-14 w-full" />
    <Skeleton className="block h-14 w-full" />
  </div>
);

const resumeLabel = (item: ApplicationListItem): string => `${item.company} · ${item.target_role}`;

/* A CV with a document to show: Ready, and its file composed. */
const isReady = (item: ApplicationListItem): boolean =>
  item.preparation_state === "ready" && item.document_hash != null;

/* A CV is found by its employer or its role. The whole list is already here, so the field
   narrows it in place rather than asking the server again on every keystroke. */
const matchesQuery = (item: ApplicationListItem, query: string): boolean => {
  const needle = query.trim().toLocaleLowerCase();
  return needle === "" || `${item.company} ${item.target_role}`.toLocaleLowerCase().includes(needle);
};

const AttentionBadge = () => (
  <StatusBadge icon={false} tone="progress" variant="soft">
    דורש טיפול
  </StatusBadge>
);

/* No Application exists yet: the offer to start one is the whole page - and, since a CV
   is built from the reader's facts, the way to fill those in first. */
const EmptyLibrary = () => (
  <EmptyState className="flex flex-col items-center justify-center max-lg:border-0 max-lg:px-3 max-lg:py-14 lg:min-h-[32rem]">
    <h2 className="text-heading-md font-extrabold text-cv-text lg:text-title">עוד אין קורות חיים</h2>
    <p className="mt-2 max-w-md text-body text-cv-text-muted">
      מדביקים מודעת משרה, והמערכת בונה ממנה קורות חיים מותאמים מתוך העובדות שלך.
    </p>
    <div className="mt-6 flex w-full flex-col items-center gap-3 lg:w-auto lg:flex-row lg:gap-2.5">
      <Link className={buttonClasses("primary", "w-full lg:w-auto", "large")} to={routePaths.newApplication}>
        <Plus aria-hidden="true" className="size-icon-md" />
        קליטת משרה ראשונה
      </Link>
      <Link className={buttonClasses("secondary", "w-full lg:w-auto")} to={routePaths.facts}>
        <BookOpen aria-hidden="true" className="size-icon-md" />
        קודם למלא את מאגר העובדות
      </Link>
    </div>
  </EmptyState>
);

/* A phone's top bar has no room for the new-job command, so there it floats above the
   bottom navigation, where a thumb reaches it. On a wide screen it is the sidebar's. */
const NewApplicationFab = () => (
  <>
    <div aria-hidden="true" className="h-16 lg:hidden" />
    <PhonePinned>
      <Link
        aria-label="קליטת משרה חדשה"
        className={buttonClasses(
          "primary",
          "fixed end-4 bottom-[calc(var(--cv-bottom-nav-height)+1rem)] z-(--cv-z-sticky) h-14 rounded-fab ps-4.5 pe-5 shadow-fab lg:hidden",
        )}
        to={routePaths.newApplication}
      >
        <Plus aria-hidden="true" className="size-icon-lg" />
        משרה חדשה
      </Link>
    </PhonePinned>
  </>
);

/* The way between the list's pages. In a right-to-left page the previous one is on the
   right and the next on the left, so each arrow points where it leads. */
const ListPager = ({
  onPage,
  page,
  pageCount,
}: {
  onPage: (page: number) => void;
  page: number;
  pageCount: number;
}) => (
  <nav aria-label="דפדוף ברשימה" className="flex items-center justify-between gap-2">
    <button
      className={buttonClasses("ghost", undefined, "compact")}
      disabled={page === 0}
      onClick={() => onPage(page - 1)}
      type="button"
    >
      <ChevronRight aria-hidden="true" className="size-icon-md" />
      הקודם
    </button>
    <span className="text-label text-cv-text-muted tabular-nums">
      עמוד {page + 1} מתוך {pageCount}
    </span>
    <button
      className={buttonClasses("ghost", undefined, "compact")}
      disabled={page >= pageCount - 1}
      onClick={() => onPage(page + 1)}
      type="button"
    >
      הבא
      <ChevronLeft aria-hidden="true" className="size-icon-md" />
    </button>
  </nav>
);

/* The reader's CVs in one place: a list beside the chosen one. A Ready CV shows its
   document - composed on request, the same page the PDF carries - and its file. One still
   in preparation has no document to show, so its row leads straight to its Application,
   where its stages and the way on are. The chosen Ready CV is in the address
   (`?application=`), so a link, and every "back" from an Application, opens on it. */
export const ResumesPage = () => {
  const isPhone = useIsPhone();
  const [searchParams, setSearchParams] = useSearchParams();
  const list = useQuery(applicationListQueryOptions(listQuery));
  const [query, setQuery] = useState("");
  const [requestedPage, setPage] = useState(0);
  const queryClient = useQueryClient();
  const [deleting, setDeleting] = useState<ApplicationListItem | null>(null);
  const allItems = list.data?.items ?? [];
  const items = allItems.filter((item) => matchesQuery(item, query));
  const inProgress = items.filter((item) => !isReady(item));
  const ready = items.filter(isReady);
  /* One sequence across both sections - in preparation first, as they are shown - cut
     into pages; a section empty on this page is not shown on it. */
  const ordered = [...inProgress, ...ready];
  const pageCount = Math.max(1, Math.ceil(ordered.length / ROWS_PER_PAGE));
  const page = Math.min(requestedPage, pageCount - 1);
  const pageItems = ordered.slice(page * ROWS_PER_PAGE, (page + 1) * ROWS_PER_PAGE);
  const requestedId = searchParams.get("application");
  /* Only a Ready CV is shown here. Unasked, a wide screen opens on the newest one - its
     document is what this screen is for. */
  const selected = ready.find((item) => item.id === requestedId) ?? (isPhone ? undefined : ready[0]);

  /* Which way the reader last moved on a phone, list to record or back, so the screen
     that arrives slides in from that side. Unset until they move: the first screen only
     takes the page's own entrance. */
  const [movement, setMovement] = useState<"forward" | "back" | null>(null);

  const select = (applicationId: string | null) => {
    setMovement(applicationId === null ? "back" : "forward");
    const next = new URLSearchParams(searchParams);
    if (applicationId === null) next.delete("application");
    else next.set("application", applicationId);
    setSearchParams(next);
  };

  /* Deleting a CV deletes its Application - the one record both screens show. It leaves
     the list, so the address stops naming it and the screen falls back to its default. */
  const deleteMutation = useMutation({
    mutationFn: (applicationId: string) => deleteApplication(applicationId),
    onSuccess: async (_deleted, applicationId) => {
      await invalidateApplicationViews(queryClient, applicationId);
      if (searchParams.get("application") === applicationId) select(null);
    },
  });

  const row = (item: ApplicationListItem) => (
    <ListRow
      className={item.id === selected?.id ? "bg-cv-nav-active-bg font-bold" : undefined}
      icon={isReady(item) ? FileText : PencilLine}
      key={item.id}
      label={
        <span className="flex flex-col py-2 whitespace-normal">
          <span>{item.company}</span>
          <span className="text-label font-normal text-cv-text-muted">{item.target_role}</span>
        </span>
      }
      {...(isReady(item) ? { onClick: () => select(item.id) } : { to: routePaths.application(item.id) })}
      trailing={isReady(item) ? undefined : applicationAttention(item) !== null ? <AttentionBadge /> : "בהכנה"}
    />
  );

  /* A section's count is all of its CVs, not only the ones on this page. */
  const section = (title: string, total: number, sectionItems: ApplicationListItem[]) =>
    sectionItems.length === 0 ? null : (
      <section aria-label={title} className="flex flex-col gap-2">
        <h2 className="text-label font-bold text-cv-text-muted">
          {title} ({total})
        </h2>
        <ListCard>{sectionItems.map(row)}</ListCard>
      </section>
    );

  const listColumn = (
    <div
      className={
        isPhone
          ? cx("flex w-full flex-col gap-4", movement === "back" && "cv-push-back")
          : "flex w-80 shrink-0 flex-col gap-4 self-start"
      }
    >
      <label className="sr-only" htmlFor="resume-search">
        חיפוש קורות חיים
      </label>
      <SearchInput
        id="resume-search"
        onChange={(event) => {
          setQuery(event.target.value);
          setPage(0);
        }}
        placeholder="חיפוש לפי חברה או תפקיד"
        value={query}
      />
      {items.length === 0 ? (
        <p className="text-body text-cv-text-muted">לא נמצאו קורות חיים שתואמים לחיפוש.</p>
      ) : (
        <>
          {section(
            "בהכנה",
            inProgress.length,
            pageItems.filter((item) => !isReady(item)),
          )}
          {section("מוכנים", ready.length, pageItems.filter(isReady))}
          {pageCount > 1 ? <ListPager onPage={setPage} page={page} pageCount={pageCount} /> : null}
        </>
      )}
    </div>
  );

  /* The chosen CV's head. On a phone the way back and the delete share the top row, so
     the two commands under the name split it evenly; on a wide screen the name holds the
     start side and the commands the end, the main one last. */
  const deleteButton = (item: ApplicationListItem) => (
    <button
      aria-label="מחיקת קורות החיים"
      className={buttonClasses("ghost", "text-cv-text-muted hover:text-cv-text", "icon")}
      onClick={() => setDeleting(item)}
      title="מחיקה"
      type="button"
    >
      <Trash2 aria-hidden="true" className="size-icon-md" />
    </button>
  );

  const detail =
    selected?.document_hash == null ? null : (
      <section
        aria-label={resumeLabel(selected)}
        className={cx(
          "flex min-w-0 flex-1 flex-col gap-4",
          isPhone ? movement === "forward" && "cv-push-forward" : "cv-settle-in",
        )}
        key={selected.id}
      >
        {isPhone ? (
          <div className="-mx-2 -mt-1 flex items-center justify-between">
            <button className={buttonClasses("ghost", undefined, "compact")} onClick={() => select(null)} type="button">
              <ArrowRight aria-hidden="true" className="size-icon-md" />
              חזרה לרשימה
            </button>
            {deleteButton(selected)}
          </div>
        ) : null}
        <div className="flex flex-col gap-3.5 lg:flex-row lg:items-end lg:justify-between lg:gap-4">
          <div className="min-w-0">
            <h2
              className="line-clamp-2 text-heading-md font-extrabold break-words text-cv-text lg:text-heading-card"
              dir="auto"
            >
              {selected.target_role}
            </h2>
            <p className="mt-0.5 truncate text-support text-cv-text-muted" dir="auto">
              {selected.company}
            </p>
          </div>
          <div className="grid grid-cols-2 gap-2 lg:flex lg:shrink-0 lg:items-center">
            {isPhone ? null : deleteButton(selected)}
            <a
              className={buttonClasses("primary", "lg:order-last")}
              href={documentPdfHref(selected.id, selected.document_hash)}
            >
              <Download aria-hidden="true" className="size-icon-md" />
              הורדת PDF
            </a>
            <Link className={buttonClasses("secondary")} to={routePaths.ready(selected.id)}>
              <ArrowUpLeft aria-hidden="true" className="size-icon-md" />
              פתיחת המועמדות
            </Link>
          </div>
        </div>
        {/* On a phone the page runs to the screen's edges, so the document is as large
            as the screen allows. */}
        <DocumentFrame
          canvasPadding={isPhone ? 8 : undefined}
          className="w-full max-sm:-mx-4 max-sm:w-auto max-sm:rounded-none max-sm:border-x-0"
          key={selected.id}
          scroll="page"
          src={documentPreviewSrc(selected.id, selected.document_hash)}
          title={`קורות החיים: ${resumeLabel(selected)}`}
        />
      </section>
    );

  /* A wide screen with nothing Ready has no document to show beside the list. */
  const noDocument = (
    <EmptyState className="flex min-h-[24rem] flex-1 flex-col items-center justify-center">
      <h2 className="text-heading-md font-extrabold text-cv-text">עוד אין קורות חיים מוכנים</h2>
      <p className="mt-2 max-w-md text-body text-cv-text-muted">
        בחירה במשרה שבהכנה פותחת אותה, עם השלבים שלה והדרך להמשיך.
      </p>
    </EmptyState>
  );

  return (
    <PageShell description="כל קורות החיים שלך: מה שמוכן להורדה ומה שעוד בהכנה." title="קורות החיים" titleInPhoneBar>
      <QueryState
        error={list.error}
        errorTitle="לא ניתן לטעון את קורות החיים"
        loading={list.isPending}
        loadingState={resumesLoading}
        onRetry={() => void list.refetch()}
      >
        {allItems.length === 0 ? (
          <EmptyLibrary />
        ) : (
          <>
            {isPhone ? (
              (detail ?? listColumn)
            ) : (
              <div className="flex items-start gap-6">
                {listColumn}
                {detail ?? noDocument}
              </div>
            )}
            {/* A phone showing one CV gives its bottom edge to the document. */}
            {isPhone && detail !== null ? null : <NewApplicationFab />}
            <DeleteApplicationDialog
              application={deleting}
              onCancel={() => setDeleting(null)}
              onConfirm={() => {
                if (deleting !== null) deleteMutation.mutate(deleting.id, { onSettled: () => setDeleting(null) });
              }}
              pending={deleteMutation.isPending}
            />
          </>
        )}
      </QueryState>
    </PageShell>
  );
};
