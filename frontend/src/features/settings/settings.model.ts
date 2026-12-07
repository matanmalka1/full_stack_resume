import type { Settings, UpdateSettingsRequest } from "@/api/contracts";

/* Moved beside the request it builds, so a screen outside Settings that writes one
   field - the template picker on every CV step - sends the same body this form does. */
export { editableSettings } from "@/api/settings";

/* The three reasoning efforts by name: the setting that picks the default, and every run
   report that says which one a run used. */
export const reasoningEffortLabels: Record<NonNullable<Settings["default_reasoning_effort"]>, string> = {
  low: "נמוך",
  medium: "בינוני",
  high: "גבוה",
};

/* The three colour schemes by name, as the theme control and a settings conflict say them. */
export const themeLabels: Record<Settings["ui_theme"], string> = {
  light: "בהיר",
  dark: "כהה",
  system: "לפי המכשיר",
};

export const settingsFieldLabels: Record<keyof UpdateSettingsRequest, string> = {
  auto_generate_when_review_not_required: "יצירת טיוטה אוטומטית",
  default_ai_model: "מודל AI",
  default_reasoning_effort: "מאמץ חשיבה",
  ui_density: "צפיפות תצוגה",
  ui_text_size: "גודל טקסט",
  ui_theme: "ערכת צבעים",
  default_template: "תבנית ברירת מחדל",
};

export const settingValueLabel = (value: UpdateSettingsRequest[keyof UpdateSettingsRequest]): string => {
  if (value == null) return "ברירת מחדל של הסביבה";
  if (typeof value === "boolean") return value ? "פעיל" : "כבוי";
  const labels: Record<string, string> = {
    ...themeLabels,
    comfortable: "נוחה",
    compact: "צפופה",
    normal: "רגיל",
    large: "גדול",
    ...reasoningEffortLabels,
  };
  return labels[value] ?? value;
};
