import { toLocalDate } from "../weeks/weekDates";

/** Whether the entry touches this "YYYY-MM-DD" day. */
export function touches(entry: { start_at: string; end_at: string }, day: string): boolean {
  const first = toLocalDate(new Date(entry.start_at));
  // A moment before the end, so something ending at midnight does not mark the next day.
  const last = toLocalDate(new Date(new Date(entry.end_at).getTime() - 1));
  return first <= day && day <= last;
}
