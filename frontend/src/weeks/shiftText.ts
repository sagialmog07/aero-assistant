/** How shifts and positions are written on the screens. */

export const PLATFORM: Record<string, string> = { "2c": "2C", "3b": "3B" };
export const SEQUENCE: Record<string, string> = { air: "אווירי", ground: "קרקעי" };
const ROLE: Record<string, string> = { operator: "מפעיל", technician: "טכנאי" };

export function roleName(jobRole: string, position: number): string {
  if (position === 1) return jobRole === "operator" ? "מנהל משמרת" : "מוביל טכני";
  return `${ROLE[jobRole] ?? jobRole} ${position}`;
}

export function formatTime(isoString: string): string {
  return new Date(isoString).toLocaleTimeString("he-IL", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Jerusalem",
  });
}
