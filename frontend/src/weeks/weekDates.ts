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

const ISRAEL = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Jerusalem",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

/**
 * The date in Israel ("YYYY-MM-DD") of a moment, wherever the device is: the department
 * counts days there (spec).
 */
export function israelDay(moment: string | Date): string {
  return ISRAEL.format(new Date(moment));
}

export function currentWeekStart(): string {
  return weekOf(israelDay(new Date()));
}

export function nextWeekStart(): string {
  return addWeeks(currentWeekStart(), 1);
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

/** A "YYYY-MM-DD" date as a Date object, for asking its day of the week or showing it. */
export function localDay(dateStr: string): Date {
  // Parse as local midnight, not UTC (avoids off-by-one with timezone offsets)
  const parts = dateStr.split("-").map(Number);
  return new Date(parts[0]!, parts[1]! - 1, parts[2]);
}

/**
 * The week named in the address: "current", "next", or the date of a Sunday such as
 * "2027-01-10". Anything else gives the fallback.
 */
export function weekFrom(which: string | undefined, fallback: "current" | "next"): string {
  if (which === "current" || which === "next") return weekStartFor(which);
  if (which && /^20\d\d-\d\d-\d\d$/.test(which)) {
    const day = localDay(which);
    // The second check refuses dates such as 2027-02-31, which would roll over.
    if (day.getDay() === 0 && toLocalDate(day) === which) return which;
  }
  return weekStartFor(fallback);
}

/** How a week is written in an address. */
export function weekSegment(weekStart: string): string {
  if (weekStart === currentWeekStart()) return "current";
  if (weekStart === nextWeekStart()) return "next";
  return weekStart;
}

export function addWeeks(weekStart: string, count: number): string {
  const day = localDay(weekStart);
  day.setDate(day.getDate() + 7 * count);
  return toLocalDate(day);
}

/** The Sunday that starts the week of a "YYYY-MM-DD" date. */
export function weekOf(date: string): string {
  return sundayOf(localDay(date));
}

/** A week that has ended. It is shown for looking back, not for editing. */
export function isPastWeek(weekStart: string): boolean {
  return weekStart < currentWeekStart();
}
