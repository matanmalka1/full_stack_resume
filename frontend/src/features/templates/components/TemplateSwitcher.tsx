import { useQuery, useQueryClient } from "@tanstack/react-query";
import { LayoutTemplate } from "lucide-react";
import { useState } from "react";

import type { ApplicationDetail } from "@/api/contracts";
import {
  documentQueryOptions,
  documentTemplatePreviewSrc,
  invalidateDocumentViews,
  setDocumentTemplate,
} from "@/api/documents";
import { editableSettings, settingsQueryKey, settingsQueryOptions, updateSettings } from "@/api/settings";
import { type SampleLanguage, type TemplateName, templateLabel, templateSampleSrc } from "@/api/templates";
import { Callout } from "@/ui/Callout";
import { cx } from "@/ui/cx";
import { showToast } from "@/ui/toast";
import { ViewSwitch } from "@/ui/ViewSwitch";
import { TemplatePickerDialog } from "./TemplatePickerDialog";

interface TemplateSwitcherProps {
  /* Absent before an Application exists (intake). */
  applicationId?: string;
  className?: string;
  detail?: ApplicationDetail | undefined;
  disabled?: boolean;
  /* Replaces how a choice is applied to the document, for a screen that must settle
     edits of its own first (the editor). */
  onApply?: (template: TemplateName | null) => Promise<void>;
  /* Called once a choice has been applied. */
  onApplied?: (template: TemplateName | null) => void;
}

/* The CV's template, and the way to change it, on every step of the work rather than in
   the editor alone.

   Two things can be chosen, depending on how far the work has come:
   - Once the Application's document exists (from the first analysis on) the choice is the
     document's own: `setDocumentTemplate`, any state, as the editor does it. With content
     the gallery shows the reader's own CV in each template; before it, a sample.
   - Before that (intake, or an analysis still running) there is no document to hold a
     template yet. The document is created with the user's default template, so choosing
     here sets that default - which is exactly what the coming CV will open in, and what
     the dialog says it does.

   One control, compact: an icon on a phone where it shares a header row, the icon and the
   template's name from the large breakpoint. */
export const TemplateSwitcher = ({
  applicationId,
  className,
  detail,
  disabled = false,
  onApply,
  onApplied,
}: TemplateSwitcherProps) => {
  const queryClient = useQueryClient();
  /* The shell reads the settings; a step only reads what it holds, as every consumer does. */
  const settingsRead = useQuery({ ...settingsQueryOptions, enabled: false }).data;
  const settings = settingsRead?.settings;
  const hasDocument = applicationId !== undefined && detail !== undefined && detail.document_id != null;
  /* A passive reader: it fetches the document only where nothing holds it yet, and never
     refetches on its own. The editor owns its document's reads - each carries the token
     the next save sends - so a second observer must not swap that token under it. */
  const documentRead = useQuery({
    ...documentQueryOptions(applicationId ?? ""),
    enabled: hasDocument,
    refetchOnMount: false,
    refetchOnReconnect: false,
    refetchOnWindowFocus: false,
  }).data;
  const document = hasDocument ? documentRead?.document : undefined;
  const [open, setOpen] = useState(false);
  const [languageChoice, setLanguageChoice] = useState<SampleLanguage | null>(null);

  const options = settings?.available_templates ?? [];
  const current: TemplateName | null = hasDocument
    ? (document?.template ?? null)
    : (settings?.default_template ?? null);
  const loaded = settings !== undefined && (!hasDocument || document !== undefined);
  const deleted = detail?.application.deleted_at != null;
  if (deleted) return null;

  const sampleLanguage: SampleLanguage = languageChoice ?? (document?.language === "en" ? "en" : "he");
  const ownPreview = document !== undefined && document.outline != null;
  /* Approved or Ready: the content is vouched for, so the approval stays, but the PDF is
     made again in the new template. */
  const stamped = document?.preparation_state === "approved" || document?.preparation_state === "ready";

  const applyToDocument = async (template: TemplateName | null) => {
    if (applicationId === undefined) return;
    const latest = await queryClient.fetchQuery({ ...documentQueryOptions(applicationId), staleTime: 0 });
    await setDocumentTemplate(applicationId, latest.document.document_hash, template);
    await invalidateDocumentViews(queryClient, applicationId);
  };
  const applyAsDefault = async (template: TemplateName | null) => {
    const fresh = await queryClient.fetchQuery({ ...settingsQueryOptions, staleTime: 0 });
    if (fresh.etag === null) throw new Error("לא ניתן לשמור את התבנית כרגע. אפשר לנסות שוב.");
    const updated = await updateSettings(
      { ...editableSettings(fresh.settings), default_template: template },
      fresh.etag,
    );
    queryClient.setQueryData(settingsQueryKey, updated);
  };
  const apply = async (template: TemplateName | null) => {
    if (hasDocument) await (onApply ?? applyToDocument)(template);
    else await applyAsDefault(template);
    showToast({ title: `התבנית הוחלפה ל־${templateLabel(options, template)}` });
    onApplied?.(template);
  };

  const label = templateLabel(options, current);

  return (
    <>
      <button
        aria-haspopup="dialog"
        aria-label={loaded ? `החלפת תבנית, כעת ${label}` : "החלפת תבנית"}
        className={cx(
          "inline-flex shrink-0 items-center justify-center gap-1.5 rounded-pill text-label font-semibold text-cv-text transition-colors duration-200",
          "size-11 hover:bg-cv-surface-muted active:bg-cv-surface-muted disabled:pointer-events-none disabled:opacity-50",
          "lg:h-10 lg:w-auto lg:max-w-60 lg:rounded-control-sm lg:border lg:border-cv-border lg:bg-cv-surface lg:px-3",
          className,
        )}
        disabled={disabled || !loaded}
        onClick={() => setOpen(true)}
        type="button"
      >
        <LayoutTemplate aria-hidden="true" className="size-5 shrink-0 lg:size-icon-md" />
        <span className="truncate max-lg:sr-only" aria-hidden="true">
          {loaded ? label : "תבנית"}
        </span>
      </button>

      <TemplatePickerDialog
        applyLabel="החלת התבנית"
        changeWarning={
          stamped ? (
            <Callout title="ה־PDF ייווצר מחדש" tone="info">
              <p>האישור נשמר, כי התוכן לא משתנה. את ה־PDF בתבנית החדשה יוצרים מחדש בעורך הטיוטה.</p>
            </Callout>
          ) : null
        }
        current={current}
        description={
          hasDocument
            ? "התוכן לא משתנה, רק העיצוב. אפשר להחליף שוב בכל שלב."
            : "קורות החיים של המשרה ייפתחו בתבנית הזו (היא גם ברירת המחדל לקורות חיים חדשים). אפשר להחליף שוב בכל שלב."
        }
        onApply={apply}
        onClose={() => setOpen(false)}
        open={open}
        options={options}
        previewSrc={(template) =>
          ownPreview && applicationId !== undefined
            ? documentTemplatePreviewSrc(applicationId, document.document_hash, template)
            : templateSampleSrc(template, sampleLanguage)
        }
        toolbar={
          ownPreview ? undefined : (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-support text-cv-text-muted">
                {hasDocument ? "עדיין אין טיוטה, לכן מוצגים קורות חיים לדוגמה." : "מוצגים קורות חיים לדוגמה."}
              </p>
              <ViewSwitch
                label="שפת הדוגמה"
                onChange={setLanguageChoice}
                options={[
                  { label: "עברית", value: "he" },
                  { label: "אנגלית", value: "en" },
                ]}
                showLabels
                value={sampleLanguage}
              />
            </div>
          )
        }
      />
    </>
  );
};
