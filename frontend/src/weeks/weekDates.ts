/** Week calculation utilities. All weeks start on Sunday (the Israeli standard). */

const MONTHS = [
  "ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני",
  "יולי", "אוגוסט", "ספטמבר", "אוקטובר", "נובמבר", "דצמבר",
];

export const WEEK_DAY_NAMES = [
  "ראשון", "שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת",
];

/** "YYYY-MM-DD" for the most recent Sunday on or before `d` (browser local time). */
function sundayOf(d: Date): string {
  const result = new Date(d);
  result.setDate(result.getDate() - result.getDay()); // getDay() 0=Sunday
  return toLocalDate(result);
}

export function toLocalDate(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function currentWeekStart(): string {
  return sundayOf(new Date());
}

export function nextWeekStart(): string {
  const next = new Date();
  next.setDate(next.getDate() - next.getDay() + 7);
  return toLocalDate(next);
}

export function weekStartFor(which: "current" | "next"): string {
  return which === "current" ? currentWeekStart() : nextWeekStart();
}

/** "1–7 בדצמבר 2026", or "29 בנובמבר–5 בדצמבר 2026" if the week spans two months. */
export function formatWeekRange(weekStart: string): string {
  const start = localDay(weekStart);
  const end = new Date(start);
  end.setDate(end.getDate() + 6);
  if (start.getMonth() === end.getMonth()) {
    return `${start.getDate()}–${end.getDate()} ב${MONTHS[start.getMonth()]} ${start.getFullYear()}`;
  }
  return `${start.getDate()} ב${MONTHS[start.getMonth()]}–${end.getDate()} ב${MONTHS[end.getMonth()]} ${end.getFullYear()}`;
}

/** "ראשון, 1 בדצמבר" */
export function formatDayHeader(date: Date): string {
  return `${WEEK_DAY_NAMES[date.getDay()]}, ${date.getDate()} ב${MONTHS[date.getMonth()]}`;
}

/** The 7 day dates of a week, as Date objects (browser local midnight). */
export function weekDays(weekStart: string): Date[] {
  const start = localDay(weekStart);
  return Array.from({ length: 7 }, (_, i) => {
    const d = new Date(start);
    d.setDate(d.getDate() + i);
    return d;
  });
}

/** Which day of the week (0–6) does this ISO datetime fall on (browser local time)? */
export function dayIndexOf(isoDatetime: string): number {
  return new Date(isoDatetime).getDay();
}

function localDay(dateStr: string): Date {
  // Parse as local midnight, not UTC (avoids off-by-one with timezone offsets)
  const parts = dateStr.split("-").map(Number);
  return new Date(parts[0]!, parts[1]! - 1, parts[2]);
}
