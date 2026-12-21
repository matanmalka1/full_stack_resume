import { useEffect } from "react";

import type { Fact } from "@/api/contracts";
import { useAppForm } from "@/hooks/useAppForm";
import { useServerFieldErrors } from "@/hooks/useServerFieldErrors";
import { Button } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { ErrorCallout } from "@/ui/ErrorCallout";
import { Field } from "@/ui/Field";
import { Input } from "@/ui/Input";
import { useEditFact } from "../api/mutations";
import { type FactEditFields, factEditForm, factEditRequest } from "../model/factForm";
import {
  FactEnglishField,
  FactHebrewRenderingField,
  FactMeaningField,
  FactStyleField,
  FactTagsField,
} from "./FactFormFieldset";

/* The API's names for the fields this form shows errors under. */
const serverFields = {
  meaning: "meaning",
  renderings: "english",
  en: "english",
  tags: "tags",
  effective_dates: "dates",
  link_target: "link",
} as const satisfies Record<string, keyof FactEditFields>;

/* §17 `edit_fact`: what a fact says, changed in place, whether or not a document uses it.
   The earlier wording stays in the fact's history. A document that relies on the fact
   keeps its text and goes outdated, which the dialog says before the save. */
export const FactEditDialog = ({
  fact,
  headingId,
  onClose,
  onSaved,
  open,
  reason,
}: {
  fact: Fact;
  headingId: string;
  onClose: () => void;
  /* For a caller that shows the fact outside the knowledge store's own reads. */
  onSaved?: () => void;
  open: boolean;
  reason: string;
}) => {
  const form = useAppForm<FactEditFields>({ defaultValues: factEditForm(fact) });
  const {
    formState: { errors, isDirty },
    register,
    reset,
    setError,
    setValue,
    watch,
  } = form;
  const edit = useEditFact(fact.fact_id, () => {
    onSaved?.();
    onClose();
  });
  const inlineFields = useServerFieldErrors(edit.error, setError, serverFields);
  const formId = `${headingId}-form`;

  /* Each opening starts from the fact as it reads now, not from an abandoned edit. */
  useEffect(() => {
    if (open) {
      edit.reset();
      reset(factEditForm(fact));
    }
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  /* The server refuses an edit that changes nothing; leaving the form as it was found is
     simply closing it. */
  const submit = (fields: FactEditFields) => {
    if (isDirty) edit.mutate({ ...factEditRequest(fact, fields), reason });
    else onClose();
  };

  return (
    <Dialog
      footer={
        <>
          <Button className="max-lg:hidden" onClick={onClose} size="default" variant="secondary">
            ביטול
          </Button>
          <Button
            className="max-lg:min-h-11 max-lg:rounded-pill"
            form={formId}
            pending={edit.isPending}
            pendingLabel="שומר…"
            size="default"
            type="submit"
          >
            שמירת העובדה
          </Button>
        </>
      }
      headingId={headingId}
      onClose={onClose}
      open={open}
      size="wide"
      title="עריכת העובדה"
    >
      <p className="mb-4 text-support leading-6 text-cv-text-muted">
        הנוסח הקודם נשמר בהיסטוריה. קורות חיים שמשתמשים בעובדה לא ישתנו, אבל יסומנו כלא עדכניים.
      </p>
      <form className="flex flex-col gap-4.5" id={formId} onSubmit={form.handleSubmit(submit)}>
        <FactStyleField onChange={(style) => setValue("style", style, { shouldDirty: true })} value={watch("style")} />
        <div className="grid gap-4 lg:grid-cols-2 lg:gap-3.5">
          <FactHebrewRenderingField register={register} />
          <FactEnglishField errors={errors} register={register} />
          <FactTagsField errors={errors} register={register} />
          <Field error={errors.dates?.message} label="תאריכים" optional>
            {(control) => <Input {...control} {...register("dates")} dir="auto" />}
          </Field>
          {fact.link_target == null ? null : (
            <Field error={errors.link?.message} label="כתובת הקישור" optional>
              {(control) => <Input {...control} {...register("link")} dir="ltr" />}
            </Field>
          )}
          <FactMeaningField errors={errors} register={register} />
        </div>
        {edit.error === null ? null : (
          <ErrorCallout
            error={edit.error}
            fallbackDetail="העובדה לא השתנתה. אפשר לנסות שוב."
            inlineFields={inlineFields}
            title="העובדה לא נשמרה"
          />
        )}
      </form>
    </Dialog>
  );
};
