/** How the coordinator's weekly priorities are written on the screen. */

import type { components } from "../api/schema";
import { formatTime, PLATFORM } from "./shiftText";
import { formatDayHeader, israelDay, localDay } from "./weekDates";

type Priority = components["schemas"]["PriorityOut"];
type Reason = NonNullable<Priority["reason"]>;

export const REASONS: Record<Reason, string> = {
  shift_gone: "המשמרת בוטלה או עברה לשבוע אחר",
  not_schedulable: "העובד הושבת או שאין לו תפקיד",
  not_qualified: "לא מתאים לאף עמדה במשמרת",
  not_available: "לא זמין (אילוץ או היעדרות)",
  short_rest: "משמרת אחרת שלו קרובה מדי (פחות מ-12 שעות מנוחה)",
  at_their_number: "כבר הגיע לכמות המשמרות שביקש",
  position_free: "יש עמדה פנויה: אפשר לשבץ או להריץ שיבוץ",
  no_position_left: "כל העמדות המתאימות תפוסות",
  too_few_positions: "במשמרת פחות עמדות מהמספר שהתבקש",
  another_could_take_it: "מישהו אחר יכול לקחת את העמדה: אפשר להחליף ידנית",
  nobody_else: "אף אחד אחר לא יכול לאייש את העמדה",
  shift_started: "המשמרת כבר התחילה",
};

export function shiftLabel(shift: { report_at: string; location: string; platform: string }): string {
  const day = formatDayHeader(localDay(israelDay(shift.report_at)));
  return `${day} ${formatTime(shift.report_at)} · ${shift.location} · ${PLATFORM[shift.platform] ?? shift.platform}`;
}

/** The priority as a sentence, such as "אביב במשמרת ...". */
export function describe(priority: Priority): string {
  const name = priority.person ? `${priority.person.first_name} ${priority.person.last_name}` : "";
  const shift = priority.shift ? shiftLabel(priority.shift) : "משמרת שכבר לא בשבוע";
  switch (priority.kind) {
    case "person_on_shift":
      return `${name} במשמרת ${shift}`;
    case "person_not_on_day":
      return `עדיף בלי ${name} ביום ${formatDayHeader(localDay(priority.day ?? ""))}`;
    case "certified_on_shift":
      return `לפחות ${priority.count} מוסמכים ל-${PLATFORM[priority.certification ?? ""] ?? priority.certification} במשמרת ${shift}`;
    case "not_days_in_a_row":
      return `${name} לא יומיים ברצף`;
  }
}

