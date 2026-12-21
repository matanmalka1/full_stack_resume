import type { EditFactRequest, Fact } from "@/api/contracts";
import type { FactSource, FactStyle } from "./factLabels";

/* The one shape every fact-writing form binds to. The call sites send different requests
   from it - a new fact, a fact captured from a draft claim, an edit of a fact - but a
   person fills in the same things each time, so the fields, their defaults and their
   validation rules live here rather than being restated per form. */
export interface FactFormFields {
  english: string;
  hebrew: string;
  meaning: string;
  source: FactSource;
  style: FactStyle;
  tags: string;
}

/* Which knowledge file a new fact lands in by default. Only the active Profile's own
   track is guessed; the person can still pick any source, and a fact that belongs
   nowhere in particular is filed by hand. */
export const defaultFactSource = (profile: string | null): FactSource =>
  profile === "development" ? "development.json" : "sales.json";

export const emptyFactForm = (profile: string | null, meaning = ""): FactFormFields => ({
  english: "",
  hebrew: "",
  meaning,
  source: defaultFactSource(profile),
  style: "bullet",
  tags: "",
});

/* An edit reaches two more things than a new fact does: when it was true, and - on a fact
   that is a link - where the link leads. A fact's knowledge file is not among them. */
export interface FactEditFields extends FactFormFields {
  dates: string;
  link: string;
}

export const factEditForm = (fact: Fact): FactEditFields => ({
  dates: fact.effective_dates ?? "",
  english: fact.renderings.en ?? "",
  hebrew: fact.renderings.he ?? "",
  link: fact.link_target ?? "",
  meaning: fact.meaning,
  source: fact.source as FactSource,
  style: fact.resume_style as FactStyle,
  tags: fact.tags.join(", "),
});

/* The edit as the API takes it. A field left empty that the fact may live without -
   Hebrew, dates, the link - is cleared. */
export const factEditRequest = (fact: Fact, fields: FactEditFields): Omit<EditFactRequest, "reason"> => ({
  meaning: fields.meaning.trim(),
  renderings: {
    en: fields.english.trim(),
    ...(fields.hebrew.trim() === "" ? {} : { he: fields.hebrew.trim() }),
  },
  tags: parseFactTags(fields.tags),
  resume_style: fields.style,
  effective_dates: fields.dates.trim() === "" ? null : fields.dates.trim(),
  ...(fact.link_target == null ? {} : { link_target: fields.link.trim() === "" ? null : fields.link.trim() }),
});

export const parseFactTags = (value: string): string[] =>
  value
    .split(",")
    .map((tag) => tag.trim())
    .filter(Boolean);

/* Field-level rules that stop an obviously empty write before it leaves the browser.
   The server's own validation stays authoritative - these only spare the round trip and
   name the missing field where the person is looking. */
export const factFieldRules = {
  english: { validate: (value: string) => value.trim() !== "" || "יש להזין ניסוח באנגלית." },
  meaning: { validate: (value: string) => value.trim() !== "" || "יש להזין משמעות." },
  tags: { validate: (value: string) => parseFactTags(value).length > 0 || "יש להזין תגית אחת לפחות." },
} as const;
