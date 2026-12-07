import { CircleAlert, CircleCheck, Link2, LoaderCircle } from "lucide-react";
import type { ClipboardEvent } from "react";
import type { UseFormRegister } from "react-hook-form";

import type { JobPostingImportReason } from "@/api/applications";
import { Button } from "@/ui/Button";
import { Field } from "@/ui/Field";
import { Input } from "@/ui/Input";
import { LiveRegion } from "@/ui/LiveRegion";
import { SOURCE_URL_MAX_CHARACTERS, validateSourceUrl } from "@/features/application-detail";
import type { ApplicationIntakeFields } from "../model/applicationIntake";
import type { ImportedField, JobPostingImportState } from "../hooks/useJobPostingImport";

const IMPORTABLE_URL = /^https?:\/\/\S+$/i;

const isImportableUrl = (value: string): boolean => IMPORTABLE_URL.test(value.trim());

const fieldNames: Record<ImportedField, string> = {
  company: "החברה",
  target_role: "התפקיד",
  job_text: "טקסט המודעה",
};

const failureMessages: Record<JobPostingImportReason, string> = {
  invalid_url: "זה לא נראה כמו קישור למודעה. הקישור צריך להתחיל ב-https://.",
  blocked_address: "אי אפשר לקרוא קישור לכתובת פנימית או מקומית.",
  unreachable: "האתר לא ענה. כדאי לבדוק את הקישור, או להעתיק את המודעה ולהדביק אותה למטה.",
  not_found: "לא נמצאה מודעה בקישור הזה. ייתכן שהמשרה כבר הוסרה.",
  refused: "האתר לא מאפשר לקרוא את המודעה מכאן. אפשר להעתיק את המודעה ולהדביק אותה למטה.",
  site_error: "האתר החזיר שגיאה. אפשר לנסות שוב, או להעתיק את המודעה ולהדביק אותה למטה.",
  not_html: "הקישור לא מוביל לדף אינטרנט, אלא לקובץ.",
  too_large: "הדף גדול מכדי לקרוא אותו. אפשר להעתיק את המודעה ולהדביק אותה למטה.",
  no_posting: "לא נמצא טקסט של מודעה בדף. אפשר להעתיק את המודעה ולהדביק אותה למטה.",
};

const listed = (fields: ImportedField[]): string => {
  const names = fields.map((field) => fieldNames[field]);
  if (names.length <= 1) return names.join("");
  return `${names.slice(0, -1).join(", ")} ו${names.at(-1) ?? ""}`;
};

const doneMessage = (filled: ImportedField[], kept: ImportedField[], wholePage: boolean): string => {
  const parts: string[] = [];
  if (filled.length > 0) parts.push(`מולאו מהמודעה: ${listed(filled)}. כדאי לעבור עליהם לפני השמירה.`);
  /* No structured posting on the page: its text is the page's main text, which can carry
     the site's own lines around the posting. */
  if (wholePage && filled.includes("job_text"))
    parts.push("הטקסט נלקח מהדף כולו, אז כדאי למחוק ממנו שורות שאינן חלק מהמודעה.");
  if (kept.length > 0) parts.push(`${listed(kept)} לא הוחלפו, כי כבר הוזן בהם טקסט.`);
  const missing = (["company", "target_role"] as const).filter(
    (field) => !filled.includes(field) && !kept.includes(field),
  );
  if (missing.length > 0) parts.push(`לא נמצאו בדף: ${listed(missing)}. יש להשלים ידנית.`);
  return parts.join(" ");
};

interface JobLinkFieldProps {
  error: string | undefined;
  importState: JobPostingImportState;
  onImport: (url: string) => void;
  onInputChanged: (field: keyof ApplicationIntakeFields) => void;
  register: UseFormRegister<ApplicationIntakeFields>;
  sourceUrl: string;
}

/* The posting's link, first on the form: pasting one reads the page and fills the job's
   details, and the press beside it reads a typed or edited link again. Saving never
   needs it - a posting pasted below is enough. */
export const JobLinkField = ({
  error,
  importState,
  onImport,
  onInputChanged,
  register,
  sourceUrl,
}: JobLinkFieldProps) => {
  const loading = importState.status === "loading";

  /* The paste lands in the field as usual; the read starts with the pasted link rather
     than the field's value, which the browser has not updated yet. */
  const onPaste = (event: ClipboardEvent<HTMLInputElement>) => {
    const pasted = event.clipboardData.getData("text").trim();
    const input = event.currentTarget;
    const replacesWholeValue =
      input.value === "" || (input.selectionStart === 0 && input.selectionEnd === input.value.length);
    if (replacesWholeValue && isImportableUrl(pasted)) onImport(pasted);
  };

  const status =
    importState.status === "loading" ? (
      <span className="flex items-center gap-1.5 text-cv-text-muted">
        <LoaderCircle aria-hidden="true" className="size-icon-sm animate-spin motion-reduce:animate-none" />
        קורא את המודעה מהקישור…
      </span>
    ) : importState.status === "done" ? (
      <span className="flex items-start gap-1.5 text-cv-text">
        <CircleCheck aria-hidden="true" className="mt-0.5 size-icon-sm shrink-0 text-cv-success" />
        {doneMessage(importState.filled, importState.kept, importState.source === "page_text")}
      </span>
    ) : importState.status === "failed" ? (
      <span className="flex items-start gap-1.5 text-cv-warning">
        <CircleAlert aria-hidden="true" className="mt-0.5 size-icon-sm shrink-0" />
        {importState.reason === null
          ? "לא הצלחנו לקרוא את המודעה מהקישור. אפשר לנסות שוב, או להעתיק את המודעה ולהדביק אותה למטה."
          : failureMessages[importState.reason]}
      </span>
    ) : null;

  return (
    <div className="flex flex-col gap-2">
      <Field
        error={error}
        hint="מדביקים קישור למשרה (LinkedIn, אתר החברה או לוח דרושים), והפרטים יתמלאו מהמודעה."
        label="קישור למודעה (לא חובה)"
      >
        {(control) => (
          <div className="flex gap-2 max-lg:flex-col">
            <Input
              {...control}
              {...register("source_url", { onChange: () => onInputChanged("source_url"), validate: validateSourceUrl })}
              /* The empty field sits on the RTL edge with its neighbours; a typed address
                 is still an LTR island. */
              className="ltr-island rtl-placeholder min-w-0 flex-1"
              dir="ltr"
              inputMode="url"
              maxLength={SOURCE_URL_MAX_CHARACTERS}
              onPaste={onPaste}
              placeholder={"⁦https://⁩"}
              type="url"
            />
            <Button
              className="shrink-0"
              disabled={!isImportableUrl(sourceUrl)}
              onClick={() => onImport(sourceUrl.trim())}
              pending={loading}
              pendingLabel="קורא…"
              size="default"
              type="button"
              variant="secondary"
            >
              <Link2 aria-hidden="true" className="size-icon-md" />
              מילוי מהקישור
            </Button>
          </div>
        )}
      </Field>
      <LiveRegion className="text-support leading-relaxed" visuallyHidden={false}>
        {status}
      </LiveRegion>
    </div>
  );
};
