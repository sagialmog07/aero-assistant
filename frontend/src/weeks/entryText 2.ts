// Constraints, preferred days and absences, written in Hebrew.
import { localDay } from "./weekDates";

const DAYS_HE = ["ראשון", "שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת"];

export function dayName(day: string): string {
  return DAYS_HE[localDay(day).getDay()] ?? day;
}

export function formatMoment(iso: string): string {
  return new Date(iso).toLocaleString("he-IL", {
    timeZone: "Asia/Jerusalem",
    day: "numeric",
    month: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}
