/**
 * Hebrew text for every error code the API sends (D9: the server sends a stable code, the
 * screens choose the words). `tests/test_error_messages.py` in the backend fails if a code
 * has no entry here, or an entry has no code.
 */
import { ApiProblem } from "./client";

export const messages: Record<string, string> = {
  absence_started: "ההיעדרות כבר התחילה, ואי אפשר לבקש או לבטל אותה",
  account_blocked: "החשבון חסום. פנו למנהל",
  account_deactivated: "החשבון הושבת. פנו למנהל",
  already_approved: "הבקשה כבר טופלה",
  already_decided: "כבר התקבלה החלטה בבקשה הזו",
  already_linked: "אחת המשמרות כבר מקושרת למשימה אחרת",
  already_shared: "המוביל כבר משותף לשתי המשמרות",
  already_taken: "שם המשתמש או המייל נתפסו הרגע. נסו פרטים אחרים",
  assigned_to_shifts: "אי אפשר להסיר את ההסמכה: העובד משובץ למשמרות שתלויות בה. הוציאו אותו מהן קודם",
  cannot_block_self: "אי אפשר לחסום את עצמך",
  cannot_deactivate_self: "אי אפשר להשבית את עצמך",
  change_blocked: "אי אפשר לשמור את השינוי: יש עובדים שצריך להוציא מהמשמרת קודם",
  database_unavailable: "מסד הנתונים לא זמין כרגע. נסו שוב בעוד רגע",
  cross_site_request: "הבקשה נחסמה מטעמי אבטחה. רעננו את הדף ונסו שוב",
  current_device: "זה המכשיר הנוכחי. השתמשו ב\"התנתקות\"",
  day_already_preferred: "היום הזה כבר מסומן כמועדף",
  day_not_in_week: "היום לא בשבוע הזה",
  deadline_passed: "המועד האחרון לעריכת השבוע עבר",
  different_role: "אפשר לשתף רק את אותו תפקיד בשתי המשמרות",
  duplicate_priority: "העדיפות הזאת כבר קיימת לשבוע",
  email_taken: "המייל כבר בשימוש",
  employee_deactivated: "העובד מושבת ולא ניתן לשבץ אותו",
  employee_not_schedulable: "אי אפשר לשבץ את העובד (הושבת או בלי תפקיד)",
  hours_differ: "למשמרות של משימה משותפת צריכות להיות אותן שעות התייצבות וסיום",
  http_error: "משהו השתבש. נסו שוב",
  invalid_credentials: "שם המשתמש או הסיסמה שגויים",
  invalid_cursor: "הרשימה השתנתה. רעננו את הדף",
  invalid_employee_details: "פרטי העובד לא מתאימים זה לזה (למשל הסמכה בלי התפקיד שלה)",
  invalid_input: "חלק מהשדות לא תקינים",
  invalid_period: "טווח התאריכים לא תקין",
  json_required: "הבקשה נשלחה בפורמט לא נתמך",
  last_manager: "חייב להישאר לפחות מנהל פעיל אחד",
  lower_reading: "הקריאה נמוכה מהקילומטראז' האחרון",
  method_not_allowed: "הפעולה לא נתמכת",
  name_taken: "השם כבר בשימוש",
  needs_confirmation: "השיבוץ דורש אישור",
  not_a_lead_position: "אפשר לשתף רק עמדת מנהל משמרת או מוביל טכני",
  not_a_manager: "הפעולה מותרת למנהלים בלבד",
  not_a_week_start: "שבוע מתחיל ביום ראשון",
  not_found: "לא נמצא",
  agent_request_gone: "בקשת החיבור כבר לא תקפה. התחילו את החיבור מחדש מתוך הסוכן",
  agent_action_changed: "מה שהוצג השתנה בינתיים. בדקו שוב ואשרו אם עדיין מתאים",
  agent_action_impossible: "אי אפשר לבצע את הפעולה הזו. אפשר לדחות אותה",
  not_published: "הסידור טרם פורסם",
  not_qualified: "העובד לא מוסמך לתפקיד זה",
  not_logged_in: "צריך להתחבר מחדש",
  not_the_same_mission: "המשמרות לא שייכות לאותה משימה",
  partner_flight_outside_hours: "שעות הטיסה של המשמרת השנייה במשימה לא נכנסות בשעות החדשות",
  overlap: "העובד כבר משובץ למשמרת חופפת",
  password_change_required: "צריך להחליף את הסיסמה",
  position_taken: "המיקום כבר תפוס",
  pending_approval: "החשבון עדיין ממתין לאישור מנהל",
  plate_taken: "מספר הרישוי כבר קיים",
  tool_and_crew_required: "בלי סוג משמרת צריך לבחור כלי וכמות צוות",
  priority_not_found: "העדיפות כבר נמחקה. רעננו את הדף",
  remove_shared_lead_first: "הסירו קודם את המוביל המשותף",
  request_too_large: "הבקשה גדולה מדי",
  roster_changed: "השיבוץ השתנה בזמן ההרצה, ושום דבר לא נשמר. הריצו שוב",
  same_tool: "במשימה משותפת המשמרות צריכות להיות עם כלים שונים",
  same_tool_in_mission: "במשימה משותפת המשמרות צריכות להיות עם כלים שונים",
  draft_name_taken: "כבר יש טיוטה בשם הזה לשבוע הזה",
  draft_needs_confirmation: "ההחלה דורשת אישור. סמנו את התיבות והחילו שוב",
  draft_outdated: "הסידור השתנה מאז שהטיוטה הוצגה, ושום דבר לא נשמר. הציגו אותה שוב",
  too_many_drafts: "אפשר לשמור עד 20 טיוטות בשבוע. מחקו טיוטה ונסו שוב",
  week_over: "השבוע הסתיים, ואי אפשר לשמור לו טיוטות",
  option_outdated: "הנתונים השתנו מאז שהאפשרויות חושבו, ושום דבר לא נשמר. חשבו אפשרויות מחדש",
  schedule_running: "שיבוץ אחר רץ כרגע. נסו שוב בעוד רגע",
  server_error: "תקלה בשרת. נסו שוב מאוחר יותר",
  shift_cancelled: "המשמרת בוטלה",
  invalid_cancel_note: "צריך לכתוב פירוט לביטול, עד 100 תווים",
  swap_not_published: "אפשר לבקש חילוף רק במשמרת שהסידור שלה פורסם",
  swap_shift_over: "המשמרת כבר התחילה או בוטלה, ואי אפשר לבקש חילוף",
  swap_already_open: "כבר יש בקשת חילוף פתוחה לעמדה הזו",
  swap_closed: "הבקשה כבר נסגרה",
  swap_cannot_take: "אי אפשר להחליף בעמדה הזו: חסרה הסמכה, או שיש משמרת באותו זמן",
  swap_not_a_volunteer: "העובד/ת שנבחר/ה לא התנדב/ה",
  shift_has_people: "במשמרת היו עובדים, ולכן אפשר רק לבטל אותה",
  shift_not_cancelled: "אפשר להוריד מהשבועית רק משמרת שבוטלה",
  shift_not_in_week: "המשמרת לא בשבוע הזה, או שבוטלה",
  shortfalls_not_approved: "אי אפשר לפרסם: יש עובדים מתחת לחוזה שעוד לא אושרו",
  signup_limit_reached: "מכסת ההרשמות להיום נגמרה. נסו מחר או פנו למנהל",
  stale_data: "מישהו שינה את הנתונים בינתיים. רעננו ונסו שוב",
  too_many_attempts: "יותר מדי ניסיונות. נסו שוב בעוד 15 דקות",
  too_many_constraints: "הגעתם למספר האילוצים המרבי לשבוע (50)",
  too_many_priorities: "אפשר עד 50 עדיפויות בשבוע",
  too_many_signups_here: "יותר מדי הרשמות מהרשת הזאת. נסו שוב בעוד שעה",
  push_not_set_up: "התראות לטלפון עדיין לא הוגדרו",
  unknown_push_service: "הדפדפן הזה משתמש בשירות התראות שלא נתמך",
  too_many_pending: "יש לכם כבר 20 בקשות היעדרות ממתינות",
  too_many_shifts: "כמות המשמרות גבוהה מהמותר",
  username_taken: "שם המשתמש תפוס",
  vehicle_retired: "הרכב יצא משימוש",
  site_name_taken: "כבר יש אתר פעיל בשם הזה",
  site_retired: "האתר יצא משימוש",
  tool_name_taken: "כבר יש כלי פעיל בשם הזה",
  tool_retired: "הכלי יצא משימוש, ואי אפשר לבחור בו מחדש",
  aircraft_retired: "המטוס יצא משימוש, ואי אפשר לבחור בו לגיחה חדשה",
  sortie_aircraft_busy: "המטוס הזה כבר רשום בגיחה אחרת באותן שעות",
  sortie_shift_cancelled: "המשמרת בוטלה, ואי אפשר לתעד בה גיחה",
  sortie_needs_a_crew_member: "צריך לבחור מטיס או טכנאי",
  sortie_person_role: "אחד האנשים שנבחרו לא מחזיק בתפקיד הזה או שעזב",
  sortie_times: "שעת הנחיתה חייבת להיות אחרי ההמראה, ועד 24 שעות אחריה",
  aircraft_tail_number_taken: "מספר הזנב הזה כבר שייך למטוס (גם אם יצא משימוש)",
  times_out_of_order: "סדר השעות לא תקין: התייצבות, המראה, נחיתה, סיום",
  vehicle_twice: "אותו רכב נבחר פעמיים למשמרת",
  weak_password: "הסיסמה לא עומדת בכללים",
  week_not_open: "אפשר לערוך רק את השבוע הבא ואת זה שאחריו",
  wrong_password: "הסיסמה הנוכחית שגויה",
};

const NETWORK = "אין חיבור לשרת. בדקו את החיבור ונסו שוב";

const PASSWORD_PROBLEMS: Record<string, string> = {
  "too short": "לפחות 10 תווים",
  "no capital letter": "אות גדולה באנגלית (A–Z)",
  "no symbol": "סימן (למשל ! או -)",
  "same as current": "סיסמה שונה מהנוכחית",
};

/** The Hebrew text to show for an error from a request. */
export function messageFor(error: unknown): string {
  if (!(error instanceof ApiProblem)) {
    return NETWORK;
  }
  const text = messages[error.code] ?? messages.http_error ?? "";
  const problems = error.details?.problems;
  if (error.code === "weak_password" && Array.isArray(problems)) {
    const missing = problems.map((problem) => PASSWORD_PROBLEMS[String(problem)] ?? String(problem));
    return `${text}. חסר: ${missing.join(", ")}`;
  }
  return text;
}
