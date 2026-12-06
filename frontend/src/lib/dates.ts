/** Times are stored with a time zone and always shown in Israel time. */
const ZONE = "Asia/Jerusalem";

const date = new Intl.DateTimeFormat("he-IL", {
  timeZone: ZONE,
  day: "numeric",
  month: "numeric",
  year: "numeric",
});
const time = new Intl.DateTimeFormat("he-IL", {
  timeZone: ZONE,
  hour: "2-digit",
  minute: "2-digit",
});

/** "30.11.2026 22:02". No comma: between two numbers it is misplaced in right-to-left text. */
export function formatDateTime(value: string | Date): string {
  const moment = new Date(value);
  return `${date.format(moment)} ${time.format(moment)}`;
}

const dayAndMonth = new Intl.DateTimeFormat("he-IL", { timeZone: ZONE, day: "numeric", month: "numeric" });
const weekday = new Intl.DateTimeFormat("he-IL", { timeZone: ZONE, weekday: "long" });

/** "יום שלישי 16.12". */
export function formatDayShort(value: string | Date): string {
  const moment = new Date(value);
  return `${weekday.format(moment)} ${dayAndMonth.format(moment)}`;
}

/** "13:00". */
export function formatClock(value: string | Date): string {
  return time.format(new Date(value));
}
