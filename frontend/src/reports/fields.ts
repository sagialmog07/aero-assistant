/** The rubrics of the department's shift report, in the order they appear in it. */

export interface Field {
  key: FieldKey;
  label: string;
  kind: "date" | "time" | "count" | "line" | "text";
}

export const FIELDS = [
  { key: "date", label: "תאריך", kind: "date" },
  { key: "crew", label: "צוות", kind: "text" },
  { key: "site", label: "אתר", kind: "line" },
  { key: "startTime", label: "שעת התחלה", kind: "time" },
  { key: "endTime", label: "שעת סיום", kind: "time" },
  { key: "flightsNk", label: "כמות טיסות נ.ק", kind: "count" },
  { key: "flightsIsta", label: "כמות טיסות איסתא", kind: "count" },
  { key: "notesNk", label: "הערות לטיסות נ.ק", kind: "text" },
  { key: "notesIsta", label: "הערות לטיסות איסתא", kind: "text" },
  { key: "learned", label: "דברים חדשים למדנו", kind: "text" },
  { key: "engineering", label: "הנדסה", kind: "text" },
  { key: "logistics", label: "לוגיסטיקה", kind: "text" },
  { key: "planning", label: "תכנון", kind: "text" },
  { key: "incident", label: "אירוע חריג", kind: "text" },
  { key: "toClient", label: "הערות ללקוח", kind: "text" },
  { key: "fromClient", label: "הערות מהלקוח", kind: "text" },
  { key: "outstanding", label: "מצטיין יומי", kind: "line" },
  { key: "allowance", label: 'חסכני אש"ל', kind: "line" },
] as const satisfies readonly { key: string; label: string; kind: string }[];

export type FieldKey = (typeof FIELDS)[number]["key"];
export type Report = Record<FieldKey, string> & { title: string };

export const LINE_LIMIT = 200;
export const TEXT_LIMIT = 2000;

export const DEFAULT_TITLE = "דוח משמרת";

export function emptyReport(): Report {
  const values = Object.fromEntries(FIELDS.map((field) => [field.key, ""]));
  return { ...(values as Record<FieldKey, string>), title: DEFAULT_TITLE };
}

/** "2027-01-09" as the report writes dates: "9.1.27". */
export function shortDate(date: string): string {
  const [year, month, day] = date.split("-").map(Number);
  if (!year || !month || !day) return date;
  return `${day}.${month}.${String(year % 100).padStart(2, "0")}`;
}

export interface Row {
  label: string;
  value: string; // may hold several lines
}

/** The report's table: the two hours share one row, as in the department's form. */
export function rowsOf(report: Report): Row[] {
  const rows: Row[] = [];
  for (const field of FIELDS) {
    if (field.key === "endTime") continue;
    if (field.key === "startTime") {
      rows.push({
        label: "שעה",
        value: `שעת התחלה: ${report.startTime}\nשעת סיום: ${report.endTime}`,
      });
      continue;
    }
    const value = report[field.key];
    rows.push({ label: field.label, value: field.kind === "date" ? shortDate(value) : value });
  }
  return rows;
}

export function fileName(report: Report): string {
  return `${DEFAULT_TITLE} ${shortDate(report.date)}.pdf`.replace(/[\\/:*?"<>|]/g, "-");
}
