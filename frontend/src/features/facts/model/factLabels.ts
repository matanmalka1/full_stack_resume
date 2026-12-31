import { Briefcase, CircleCheck, Code2, FileText, Sparkles, Trash2, UserRound, type LucideIcon } from "lucide-react";

import type { CreateFactRequest, Fact, FactStatus } from "@/api/contracts";
import type { Tone } from "@/ui/tone";

export type FactSource = CreateFactRequest["source"];
export type FactStyle = CreateFactRequest["resume_style"];

export const factSourceLabels: Record<FactSource, string> = {
  "common.json": "עובדות משותפות",
  "sales.json": "ניסיון במכירות",
  "development.json": "ניסיון בפיתוח",
  "situational_skills.json": "כישורים מצביים",
};

export const factStyleLabels: Record<FactStyle, string> = {
  bullet: "שורת ניסיון",
  item: "פריט",
  paragraph: "פסקה",
  heading: "כותרת",
  date: "תאריך",
  contact: "פרט קשר",
};

/* The pool's sections inside one knowledge file, in the order a CV reads them: who the
   candidate is and how to reach them, the titles and dates that frame each role, the
   summaries, the experience lines, then the short items - skills, languages, tools. */
export const factKindSections: { label: string; style: FactStyle }[] = [
  { label: "פרטי קשר", style: "contact" },
  { label: "כותרות ותפקידים", style: "heading" },
  { label: "תאריכים וקישורים", style: "date" },
  { label: "תקצירים", style: "paragraph" },
  { label: "שורות ניסיון", style: "bullet" },
  { label: "פריטים ומיומנויות", style: "item" },
];

export const factStatusLabels: Record<FactStatus, string> = {
  canonical: "פעילה",
  deleted: "נמחקה",
};

export const factStatusTones: Record<FactStatus, Tone> = {
  canonical: "success",
  deleted: "blocker",
};

export const factStatusIcons: Record<FactStatus, LucideIcon> = {
  canonical: CircleCheck,
  deleted: Trash2,
};

/* The mark a phone's pool row leads with, so the knowledge file a fact sits in reads at a
   glance even after its group heading has scrolled away. */
const factSourceIcons: Record<FactSource, LucideIcon> = {
  "common.json": UserRound,
  "sales.json": Briefcase,
  "development.json": Code2,
  "situational_skills.json": Sparkles,
};

export const factSourceIcon = (source: string): LucideIcon => factSourceIcons[source as FactSource] ?? FileText;

/* The status/source unions are open strings on the wire, so a value the backend adds
   before the frontend knows it renders as itself rather than as `undefined`. The keyed
   records above stay exhaustive for the values the contract does declare. */
export const factStatusLabel = (status: string): string => factStatusLabels[status as FactStatus] ?? status;

/* What each kind of event in a fact's trail did to it. `fact_confirmed` is written no
   more, but older trails hold it. */
const factEventLabels: Record<string, string> = {
  fact_created: "נוצרה",
  fact_confirmed: "אושרה",
  fact_edited: "נערכה",
  fact_deleted: "נמחקה",
  fact_attached_to_profile: "צורפה לפרופיל",
};

export const factEventLabel = (eventType: string): string => factEventLabels[eventType] ?? eventType;

export const factSourceLabel = (source: string): string => factSourceLabels[source as FactSource] ?? source;

export const factStyleLabel = (style: string): string => factStyleLabels[style as FactStyle] ?? style;

/* What a person calls this fact, for display only - the persisted renderings are never
   rewritten to match it. The reading language wins where the caller knows one (the draft
   editor reads a claim in the draft's own language); otherwise Hebrew leads, since this
   interface is Hebrew. `meaning` is the last resort: a fact always carries one. */
export const factLabel = (fact: Fact): string => fact.renderings.he ?? fact.renderings.en ?? fact.meaning;

export const factLabelInLanguage = (fact: Fact, language: string): string =>
  fact.renderings[language] ?? fact.renderings.en ?? fact.meaning;

/* The line under a fact's wording on the pool and on its page: its dates, when the store
   has them. A fact without dates has no line. */
export const factContextLine = (fact: Fact): string => fact.effective_dates?.trim() ?? "";

/* Sources that belong to no single career track. A fact filed under one of these is
   meant to be reused across tracks, so attaching it anywhere raises nothing. */
const TRACK_NEUTRAL_SOURCES = new Set<string>(["common.json", "situational_skills.json"]);

/* Whether attaching this fact would pull it across career tracks - a development fact
   onto a sales Profile, or the reverse. Not forbidden: a fact can legitimately cross,
   and the store allows it. It is worth naming before the write because nothing else on
   the screen would tell the reader the fact came from the other track. */
export const isCrossTrackFact = (source: string, expectedSource: string | null): boolean =>
  expectedSource !== null && !TRACK_NEUTRAL_SOURCES.has(source) && source !== expectedSource;
