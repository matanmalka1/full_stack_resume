import type {
  Operation,
  OperationFailureCode,
  OperationOutput,
  OperationPhase,
  OperationStatus,
  OperationType,
  PageFitReport,
} from "@/api/contracts";
import { type Tone } from "@/ui/tone";

/* The Hebrew vocabulary of an Operation, in one module because two surfaces speak it: the
   overlay on the screen that queued the work, and the board's row for the Application.

   They have to say the same thing about the same Operation - a status, a phase, and a
   failure are not worth two translations that can drift - so the maps live here and the
   two surfaces differ only in how much of the record they lay out. */
/* Keyed by the generated unions, so a status or phase added to the backend lifecycle
   fails the frontend build instead of reaching the screen untranslated. */
export const statusLabels: Record<OperationStatus, string> = {
  queued: "ממתינה בתור",
  running: "מתבצעת",
  succeeded: "הושלמה",
  failed: "נכשלה",
  cancelled: "בוטלה",
  interrupted: "נקטעה",
};

/* What the operation is, which the status alone never says. Keyed by the generated
   union, so a new backend operation type fails the build rather than reaching the
   heading untranslated. */
export const operationTypeLabels: Record<OperationType, string> = {
  analyze_job: "ניתוח המשרה",
  create_draft: "יצירת הטיוטה",
  regenerate_section: "יצירה מחדש של פרק",
  /* One Operation type for two commands: rewording a line, and reviewing the user's own
     wording as written (`keep_text`). The record does not say which, so the label names
     both rather than calling a review a rewrite. */
  regenerate_claim: "ניסוח או בדיקה של שורה",
  render_document: "יצירת קובץ קורות החיים",
  ask_gap_questions: "ניסוח שאלות על פערים",
  draft_gap_fact: "ניסוח עובדה מתשובה",
  review_writing: "בדיקת ניסוח",
};

/* What a run is doing, in a sentence under its heading on a screen that is nothing but
   the run. */
export const operationRunNotes: Record<OperationType, string> = {
  analyze_job: "מנתחים את המשרה ומשווים את דרישותיה לעובדות שלך…",
  create_draft: "בוחרים עובדות ומנסחים מהן את הטיוטה…",
  regenerate_section: "מנסחים את הפרק מחדש…",
  regenerate_claim: "מנסחים ובודקים את השורה…",
  render_document: "יוצרים את קובץ קורות החיים…",
  ask_gap_questions: "מנסחים שאלה לכל דרישה שלא כוסתה…",
  draft_gap_fact: "מנסחים עובדה ממתינה מתוך התשובה שלך…",
  review_writing: "קוראים את השורות ומחפשים ניסוח חלש…",
};

export const statusTones: Record<OperationStatus, Tone> = {
  queued: "progress",
  running: "progress",
  succeeded: "success",
  failed: "blocker",
  cancelled: "neutral",
  interrupted: "warning",
};

export const phaseLabels: Record<OperationPhase, string> = {
  queued: "ממתינה בתור",
  waiting_for_application: "ממתינה למועמדות",
  waiting_for_render_slot: "ממתינה לתור הרינדור",
  executing: "בביצוע",
  completed: "הושלמה",
};

/* What an operation produced, named for the reader. Provider calls are not outputs: they
   live in the AI call log, and this screen shows no provider text. */
const outputTypeLabels: Record<OperationOutput["output_type"], string> = {
  job_analysis: "ניתוח המשרה",
  cv_document: "קורות החיים",
  gap_question: "שאלה על פער",
  fact: "עובדה ממתינה",
};

/* What a succeeded Operation activated (§11); a failed or cancelled one has no outputs. */
export const outputLabels = (operation: Operation): string[] =>
  operation.outputs
    .map((output) => outputTypeLabels[output.output_type])
    .filter((label): label is string => label !== undefined);

/* Hebrew joins a list by prefixing the last item with "ו", not by placing a separator
   between the last two - so this is a prefix on the final label rather than a join
   string, and a one-item list has no conjunction at all. */
export const joinHebrewList = (labels: string[]): string =>
  labels.length <= 1 ? (labels[0] ?? "") : `${labels.slice(0, -1).join(", ")} ו${labels[labels.length - 1]}`;

/* How many proposed lines a succeeded run withheld, as its status and callout say it. */
export const withheldLabel = (count: number): string =>
  count === 1 ? "שורה אחת לא עודכנה" : `${count} שורות לא עודכנו`;

/* "עמוד אחד" or "N עמודים": a page limit in the reader's words. */
export const pagesLabel = (count: number): string => (count === 1 ? "עמוד אחד" : `${count} עמודים`);

/* How a succeeded draft was fitted to its page limit, when that is something the reader
   has to know: lines were dropped, it is still too long, or its length was not checked.
   A draft that fit as written says nothing. */
export const pageFitNotice = (operation: Operation): PageFitReport | null => {
  if (operation.status !== "succeeded" || operation.page_fit == null) return null;
  return operation.page_fit.status === "fits" ? null : operation.page_fit;
};

/* The same outcome in the few words a status row has room for. */
export const pageFitLabel = (report: PageFitReport): string => {
  switch (report.status) {
    case "trimmed":
      return `קוצרה ל־${pagesLabel(report.maximum)}`;
    case "over":
      return `חורגת מ־${pagesLabel(report.maximum)}`;
    case "unavailable":
      return "אורך העמודים לא נבדק";
    case "fits":
      return "";
  }
};

export const failureTones: Partial<Record<OperationStatus, Tone>> = {
  failed: "blocker",
  cancelled: "neutral",
  interrupted: "warning",
};

/* A run that could not reach a provider because none was configured
   (PROVIDER_NOT_CONFIGURED): the reader is told what is missing and where it is fixed. */
export const missingProviderPresentation: FailurePresentation = {
  title: "לא הוגדר ספק AI",
  guidance: "הבקשה לא נשלחה לשום ספק ושום דבר לא השתנה במועמדות. אחרי הגדרת ספק AI אפשר להריץ את הפעולה שוב.",
};

/* The same run once a provider is usable again: nothing was sent then, and it can be
   run now. */
export const providerNowConfiguredPresentation: FailurePresentation = {
  title: "לא היה ספק AI בזמן ההרצה",
  guidance: "הבקשה לא נשלחה לשום ספק ושום דבר לא השתנה במועמדות. ספק AI זמין עכשיו, ואפשר להריץ את הפעולה שוב.",
};

/* The reason line for a failure this client has no wording for yet. */
export const unknownFailureGuidance = "הפעולה לא הושלמה, והמצב הקיים נשמר. אפשר לנסות שוב.";

/* What a terminal run's summary line says when it produced nothing. "Finished" beside a
   "failed" badge read as a contradiction. */
export const terminalSummaries: Partial<Record<OperationStatus, string>> = {
  succeeded: "הפעולה הסתיימה.",
  failed: "הפעולה נכשלה ולא יצרה תוצאה.",
  cancelled: "הפעולה בוטלה ולא יצרה תוצאה.",
  interrupted: "הפעולה נקטעה ולא יצרה תוצאה.",
};

interface FailurePresentation {
  title: string;
  guidance: string;
}

/* Most backend failure details deliberately add no user-facing information beyond the
   translated presentation below. MissingFactRendering and deterministic render failures
   are different: their safe details carry the exact repair the reader needs. Keep the
   parsing narrow so a future or malformed server sentence is not echoed as UI copy. */
type FailureReason = NonNullable<Operation["failure_reason"]>;

/* The reason a run failed, in the reader's words, from the structured reason the server
   records with the failure. Keyed by the generated union, so a new reason fails the build
   until it is worded here. Nothing parses `safe_failure_detail`: it is the same reason as
   an English sentence, and matching that sentence broke silently whenever it was reworded.
   A record from before the field existed has no reason, and gets its code's guidance. */
const reasonDetails: Record<FailureReason["code"], string | null> = {
  claim_review: null,
  pdf_page_limit: null,
  missing_fact_rendering: null,
  fact_draft: "העובדה שנוסחה הוסיפה פרטים שלא הופיעו בתשובה, ולכן לא נשמרה. אפשר לענות שוב במילים שלך.",
  pdf_text_coverage: "לא ניתן לחלץ מספיק מהטקסט בקובץ ה־PDF. יש לבדוק את מבנה התוכן לפני יצירה מחדש.",
  pdf_date_range: "טווח תאריכים בקובץ ה־PDF לא נקרא ברצף, ולכן מערכת ATS לא תזהה אותו כתאריך.",
  pdf_link_targets: "בקובץ ה־PDF חסר לפחות קישור קשר צפוי אחד.",
  content_overflow: "חלק מהתוכן חורג מגבולות העמוד.",
  document_direction: "כיוון המסמך אינו מתאים לשפתו.",
  direction_isolation: "תוכן מימין לשמאל לא קיבל בידוד כיווניות תקין.",
  pdf_filename: "שם קובץ ה־PDF אינו תואם לשם הנדרש לשליחה.",
  html_missing: "קובץ ה־HTML שנוצר חסר או ריק.",
  pdf_missing: "קובץ ה־PDF שנוצר חסר או ריק.",
  pdf_corrupt: "לא ניתן לקרוא את קובץ ה־PDF שנוצר.",
  render_validation: "התוצר שנוצר לא עבר את בדיקות התקינות.",
};

export const failureReasonDetail = (reason: FailureReason | null | undefined): string | null => {
  if (reason == null) return null;
  switch (reason.code) {
    case "pdf_page_limit":
      return `קובץ ה־PDF כולל ${reason.pages} עמודים, אך הפרופיל מאפשר לכל היותר ${reason.maximum}. יש לקצר את התוכן לפני יצירה מחדש.`;
    case "missing_fact_rendering":
      return `לעובדה ${reason.fact_id} חסר ניסוח בשפה ${reason.language}.`;
    case "fact_draft":
      /* The numbers and named terms the wording added are the repair: the reader sees
         exactly what the answer did not say. */
      return (reason.unsupported ?? []).length === 0
        ? reasonDetails.fact_draft
        : `${reasonDetails.fact_draft} פרטים שלא הופיעו בתשובה: ${(reason.unsupported ?? []).join(", ")}.`;
    default:
      return reasonDetails[reason.code];
  }
};

/* A document's `last_render_error` is the same structured reason, stored as plain JSON
   next to the English detail. Only a reason this module can word is returned; anything
   else is null, and the detail stays in the log. */
export const recordedFailureDetail = (record: Record<string, unknown> | null | undefined): string | null => {
  const code = record?.code;
  if (record == null || typeof code !== "string" || !Object.hasOwn(reasonDetails, code)) return null;
  if (code === "pdf_page_limit") {
    return typeof record.pages === "number" && typeof record.maximum === "number"
      ? failureReasonDetail({ code, pages: record.pages, maximum: record.maximum })
      : null;
  }
  if (code === "missing_fact_rendering") return null;
  return reasonDetails[code as FailureReason["code"]];
};

/* Plain words for the same two guarantees: nothing changed, and nothing was produced in
   the AI's place without asking. */
const providerRetryGuidance = "שום דבר לא השתנה במועמדות, ולא נוצרה במקום זה תוצאה בלי AI. אפשר לנסות שוב.";
const providerOutputGuidance =
  "התשובה של ספק ה־AI לא הופעלה ושום דבר לא השתנה במועמדות, ולא נוצרה במקום זה תוצאה בלי AI. אפשר לנסות שוב.";

/* Failure codes are decisions a person must be able to distinguish, not technical
   decoration. This map is exhaustive over the generated union: adding a backend code
   fails the build until the screen says what it means and what remains safe. Its
   Hebrew title and guidance replace the backend-authored detail; that detail is used
   only as a forward-compatible fallback for a future code. */
export const failurePresentations: Record<OperationFailureCode, FailurePresentation> = {
  SOURCE_CHANGED: {
    title: "המקור השתנה בזמן הפעולה",
    guidance: "התוצאה לא הופעלה והמצב הקיים נשמר. יש ליצור פעולה חדשה מהאפשרות המוצגת במסך כדי להשתמש במקור העדכני.",
  },
  PROVIDER_TIMEOUT: {
    title: "ספק הבינה המלאכותית לא השיב בזמן",
    guidance: providerRetryGuidance,
  },
  PROVIDER_RATE_LIMITED: {
    title: "ספק הבינה המלאכותית הגביל את קצב הבקשות",
    guidance: providerRetryGuidance,
  },
  PROVIDER_QUOTA_EXHAUSTED: {
    title: "נגמרה המכסה או היתרה בחשבון ספק הבינה המלאכותית",
    guidance:
      "המתנה לא תפתור את זה. יש להוסיף יתרה או להגדיל את מגבלת ההוצאה או השימוש בחשבון הספק, ואז לנסות שוב. המצב הקיים נשמר.",
  },
  PROVIDER_UNAVAILABLE: {
    title: "ספק הבינה המלאכותית אינו זמין",
    guidance: providerRetryGuidance,
  },
  PROVIDER_REFUSED: {
    title: "ספק הבינה המלאכותית סירב לבקשה",
    guidance: providerRetryGuidance,
  },
  INVALID_OUTPUT: {
    title: "הצעת הספק לא הייתה בטוחה לשימוש",
    guidance: providerOutputGuidance,
  },
  CLAIM_REVIEW_UNCERTAIN: {
    title: "הבדיקה לא הצליחה לקבוע שהניסוח נתמך",
    guidance: "הניסוח לא הופעל ודבר לא השתנה. אפשר לנסות יצירה מחדש או לערוך את השורה.",
  },
  CLAIM_REVIEW_UNSUPPORTED: {
    title: "הבדיקה מצאה טענה שאינה נתמכת בעובדות",
    guidance: "הניסוח לא הופעל ודבר לא השתנה. יש ליצור ניסוח חדש או להסיר את הטענה שאינה נתמכת.",
  },
  RENDER_FAILED: {
    title: "יצירת קובץ קורות החיים נכשלה",
    guidance: "הגרסה שאושרה נשמרה והתוצר שנכשל לא הופעל. יש לתקן את הסיבה שמופיעה למעלה לפני יצירה מחדש.",
  },
  BROWSER_START_FAILED: {
    title: "מנוע יצירת הקובץ לא התחיל",
    guidance: "הגרסה שאושרה נשמרה. אפשר ליצור ניסיון חדש בלי לשנות אותה.",
  },
  MISSING_FACT_RENDERING: {
    title: "חסר ניסוח בשפת המסמך לעובדה שנבחרה",
    guidance:
      "לא נוצרה טיוטה והמצב הקיים נשמר. ניסיון חוזר מול אותם מקורות ייכשל שוב; יש להשלים ניסוח לעובדה בשפת היעד או להסיר אותה מתוכנית הבחירה.",
  },
  VALIDATION_EXECUTION_FAILED: {
    title: "לא ניתן להשלים את בדיקות הפעולה",
    guidance: "המצב שהיה פעיל לפני הפעולה נשמר. אפשר ליצור ניסיון חדש או לחזור למועמדות.",
  },
  PRECONDITION_FAILED: {
    title: "הפעולה אינה זמינה בשלב הנוכחי",
    guidance: "שום דבר לא השתנה. ניסיון חוזר יצליח רק אחרי שהמסמך, המועמדות או מאגר העובדות יגיעו למצב שהפעולה דורשת.",
  },
  INFRASTRUCTURE_FAILED: {
    title: "לא ניתן היה לקרוא או לשמור נתונים שהפעולה צריכה",
    guidance: "שום תוצאה לא הופעלה והמצב הקיים נשמר. אפשר לנסות שוב בעוד רגע.",
  },
  INTERRUPTED_TWICE: {
    title: "השרת הופעל מחדש פעמיים באמצע הפעולה",
    guidance: "הפעולה הורצה שוב אוטומטית פעם אחת ונקטעה גם אז. שום תוצאה לא הופעלה והמצב הקיים נשמר. אפשר לנסות שוב.",
  },
  PROVIDER_NOT_CONFIGURED: {
    title: "לא הוגדר ספק AI",
    guidance: "הבקשה לא נשלחה לשום ספק ושום דבר לא השתנה במועמדות. אחרי הגדרת ספק AI אפשר להריץ את הפעולה שוב.",
  },
  CANCELLED_BEFORE_ACTIVATION: {
    title: "הפעולה בוטלה לפני הפעלת התוצאה",
    guidance: "שום תוצאה לא הופעלה והמצב הקיים נשמר. קריאות ה־AI שכבר בוצעו נשמרות ביומן הקריאות.",
  },
};
