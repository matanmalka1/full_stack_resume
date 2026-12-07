import type { ReactNode } from "react";
import type { FieldErrors, UseFormRegister } from "react-hook-form";

import { Field } from "@/ui/Field";
import { Input } from "@/ui/Input";
import { LABEL_MAX_CHARACTERS } from "@/features/application-detail";
import type { ApplicationIntakeFields } from "../model/applicationIntake";

interface JobDetailsFieldsProps {
  errors: FieldErrors<ApplicationIntakeFields>;
  onInputChanged: (field: keyof ApplicationIntakeFields) => void;
  register: UseFormRegister<ApplicationIntakeFields>;
}

/* The job's two names - who and what - as one group under its own legend, side by side.
   Where it was posted is the form's first field, since a link can fill these in. */
export const JobDetailsFields = ({ errors, onInputChanged, register }: JobDetailsFieldsProps) => (
  <fieldset className="flex min-w-0 flex-col gap-3">
    <legend className="mb-3 text-label font-bold text-cv-text max-lg:mb-2.5">פרטי המשרה</legend>
    <div className="grid grid-cols-2 gap-x-2.5 gap-y-3 lg:gap-x-3.5">
      <DetailField error={errors.company?.message} label="חברה">
        {(control) => (
          <Input
            {...control}
            {...register("company", {
              onChange: () => onInputChanged("company"),
              validate: (value) => value.trim() !== "" || "יש להזין את שם החברה.",
            })}
            autoComplete="organization"
            className="rtl-placeholder"
            dir="auto"
            maxLength={LABEL_MAX_CHARACTERS}
            placeholder="שם החברה"
          />
        )}
      </DetailField>
      <DetailField error={errors.target_role?.message} label="תפקיד">
        {(control) => (
          <Input
            {...control}
            {...register("target_role", {
              onChange: () => onInputChanged("target_role"),
              validate: (value) => value.trim() !== "" || "יש להזין את תפקיד היעד.",
            })}
            className="rtl-placeholder"
            dir="auto"
            maxLength={LABEL_MAX_CHARACTERS}
            placeholder="שם התפקיד"
          />
        )}
      </DetailField>
    </div>
  </fieldset>
);

/* A field of the group: a quieter label than a standalone field's, since the legend above
   already names what the two are. The control's name and error wiring are `Field`'s. */
const DetailField = ({
  children,
  error,
  label,
}: {
  children: Parameters<typeof Field>[0]["children"];
  error: string | undefined;
  label: ReactNode;
}) => (
  <Field
    className="min-w-0 [&_label]:text-support [&_label]:font-medium [&_label]:text-cv-text-muted"
    error={error}
    label={label}
  >
    {children}
  </Field>
);
