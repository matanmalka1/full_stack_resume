type DateTimeStyle = "date" | "medium" | "short";

const formatters: Record<DateTimeStyle, Intl.DateTimeFormat> = {
  date: new Intl.DateTimeFormat("he-IL", { dateStyle: "short" }),
  medium: new Intl.DateTimeFormat("he-IL", { dateStyle: "medium", timeStyle: "short" }),
  short: new Intl.DateTimeFormat("he-IL", { dateStyle: "short", timeStyle: "short" }),
};

/* Stored timestamps are evidence. If a value cannot be parsed, keep the exact value
   visible rather than replacing it with an invented date or “Invalid”. */
export const formatDateTime = (value: string, style: DateTimeStyle = "medium"): string => {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : formatters[style].format(parsed);
};
