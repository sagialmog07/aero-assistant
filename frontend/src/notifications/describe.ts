import { formatClock, formatDateTime, formatDayShort } from "../lib/dates";
import { formatWeekRange, weekSegment } from "../weeks/weekDates";

export interface Described {
  text: string;
  to?: string; // the screen the message is about
}

type Params = Record<string, unknown>;

const text = (value: unknown) => String(value ?? "");

const when = (p: Params) => formatDateTime(text(p.report_at));
const shift = (p: Params) => `${when(p)}, ${text(p.location)}`;
const period = (p: Params) =>
  `${formatDateTime(text(p.start_at))} – ${formatDateTime(text(p.end_at))}`;
const event = (verb: string) => (p: Params) => ({
  text: `${verb}: ${text(p.title)} (${formatDateTime(text(p.start_at))})`,
  to: "/calendar",
});
const absence = (sentence: (p: Params) => string) => (p: Params) => ({
  text: `${sentence(p)} (${period(p)})`,
  to: "/calendar",
});

/** "בוטלה 18 שעות לפני ההתייצבות": what decides the compensation. */
function notice(minutes: number): string {
  if (minutes < 60) return `${Math.max(minutes, 0)} דקות`;
  return `${Math.floor(minutes / 60)} שעות`;
}

/** The Hebrew sentence for each kind the server sends; tests/test_error_messages.py checks it. */
const KINDS: Record<string, (params: Params) => Described> = {
  deadline_set: (p) => ({
    text: `מועד אחרון לשליחת אילוצים לשבוע ${formatWeekRange(text(p.week_start))}: ${formatDateTime(text(p.deadline))}`,
    to: `/me/weeks/${weekSegment(text(p.week_start))}`,
  }),
  not_submitted: (p) => {
    const names = Array.isArray(p.names) ? p.names.map(text) : [];
    const more = Number(p.count) - names.length;
    return {
      text: `לא שלחו אילוצים לשבוע ${formatWeekRange(text(p.week_start))} (${text(p.count)}): ${names.join(", ")}${more > 0 ? ` ועוד ${more}` : ""}`,
      to: `/weeks/${weekSegment(text(p.week_start))}/constraints`,
    };
  },
  signup_requested: (p) => ({ text: `בקשת הרשמה חדשה: ${text(p.name)}`, to: "/signups" }),
  km_lower: (p) => ({
    text: `${text(p.name)} עדכן/ה קילומטראז' נמוך מהקודם ל${text(p.vehicle)}: ${text(p.km)}`,
    to: "/vehicles",
  }),
  event_added: event("אירוע חדש"),
  event_changed: event("אירוע עודכן"),
  event_removed: event("אירוע בוטל"),
  absence_requested: absence((p) => `בקשת היעדרות של ${text(p.name)}`),
  absence_withdrawn: absence((p) => `${text(p.name)} ביטל/ה היעדרות`),
  absence_approved: absence(() => "ההיעדרות שלך אושרה"),
  absence_rejected: absence(() => "ההיעדרות שלך נדחתה"),
  absence_cancelled: absence(() => "ההיעדרות שלך בוטלה על ידי מנהל"),
  shift_cancelled: (p) => ({
    text: `המשמרת בוטלה: ${shift(p)}. הביטול היה ${notice(Number(p.notice_minutes))} לפני ההתייצבות`,
  }),
  shift_added: (p) => ({ text: `שובצת למשמרת חדשה: ${shift(p)}` }),
  shift_times_changed: (p) => ({
    text: `שעות המשמרת השתנו: ${shift(p)}, עד ${formatDateTime(text(p.end_at))}`,
  }),
  week_published: (p) => ({
    text: `יצאה שבועית לשבוע ${formatWeekRange(text(p.week_start))} — התחברו לאפליקציה כדי לראות`,
    to: `/weeks/${weekSegment(text(p.week_start))}/roster`,
  }),
  scramble_shift: (p) => ({
    text: `קפצה משמרת הזנקה באתר ${text(p.location)}, ב${formatDayShort(text(p.report_at))}, ${formatClock(text(p.report_at))}–${formatClock(text(p.end_at))} (${text(p.tool_name)})`,
  }),
  swap_requested: (p) => ({
    text: `מבקשים חילוף במשמרת באתר ${text(p.location)}, ב${formatDayShort(text(p.report_at))}, ${formatClock(text(p.report_at))}–${formatClock(text(p.end_at))} (${text(p.tool_name)})`,
    to: "/swaps",
  }),
  swap_suggested: (p) => ({
    text: `ביקשו ממך להחליף במשמרת באתר ${text(p.location)}, ב${formatDayShort(text(p.report_at))}, ${formatClock(text(p.report_at))}–${formatClock(text(p.end_at))} (${text(p.tool_name)})`,
    to: "/swaps",
  }),
  swap_volunteer: (p) => ({
    text: `יש מתנדב/ת לחילוף במשמרת: ${shift(p)}`,
    to: "/swaps",
  }),
  swap_approved: (p) => ({
    text:
      p.as === "replacement"
        ? `אושר: אתם מחליפים במשמרת ${shift(p)}`
        : `החילוף אושר: מישהו/י יחליף אתכם במשמרת ${shift(p)}`,
  }),
  swap_declined: (p) => ({ text: `החילוף במשמרת ${shift(p)} אושר עם מתנדב/ת אחר/ת` }),
  agent_action_waiting: () => ({ text: "סוכן מחכה לאישור שלכם", to: "/approvals" }),
  roster_changed: (p) => ({ text: `השיבוץ השתנה במשמרת: ${shift(p)}` }),
};

export function describe(kind: string, params: Params): Described {
  return KINDS[kind]?.(params) ?? { text: "הודעה חדשה" };
}
