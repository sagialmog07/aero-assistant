import { formatDateTime } from "../lib/dates";
import { formatWeekRange, weekSegment } from "../weeks/weekDates";

export interface Described {
  text: string;
  to?: string; // the screen the message is about
}

type Params = Record<string, unknown>;

const text = (value: unknown) => String(value ?? "");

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
};

export function describe(kind: string, params: Params): Described {
  return KINDS[kind]?.(params) ?? { text: "הודעה חדשה" };
}
