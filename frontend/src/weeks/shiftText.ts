/** How shifts and positions are written on the screens. */

export const SEQUENCE: Record<string, string> = { air: "אווירי", ground: "קרקעי" };
const ROLE: Record<string, string> = { operator: "מפעיל", technician: "טכנאי" };

export function roleName(jobRole: string, position: number): string {
  if (position === 1) return jobRole === "operator" ? "מנהל משמרת" : "מוביל טכני";
  return `${ROLE[jobRole] ?? jobRole} ${position}`;
}

/** Black or white, whichever reads better on a tool's color, given as "#rrggbb". */
export function textOn(color: string): "black" | "white" {
  const linear = (at: number) => {
    const part = parseInt(color.slice(at, at + 2), 16) / 255;
    return part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4;
  };
  const brightness = 0.2126 * linear(1) + 0.7152 * linear(3) + 0.0722 * linear(5);
  // Above this, black contrasts more than white does (WCAG).
  return brightness > 0.179 ? "black" : "white";
}

export function formatTime(isoString: string): string {
  return new Date(isoString).toLocaleTimeString("he-IL", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Jerusalem",
  });
}
