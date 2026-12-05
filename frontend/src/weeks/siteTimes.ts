import type { components } from "../api/schema";

type SiteOut = components["schemas"]["SiteOut"];

export interface Times {
  report_at: Date | null;
  takeoff_at: Date | null;
  landing_at: Date | null;
  end_at: Date | null;
}

export type TimeField = keyof Times;

/** Each time after the report, with how long after the one before it the site expects it. */
const CHAIN = [
  ["takeoff_at", "report_at", "to_takeoff_minutes"],
  ["landing_at", "takeoff_at", "flight_minutes"],
  ["end_at", "landing_at", "to_end_minutes"],
] as const;

function expected(site: SiteOut, before: Date | null, minutes: (typeof CHAIN)[number][2]) {
  return before ? new Date(before.getTime() + site[minutes] * 60_000) : null;
}

/** All the times from the report time and the site's durations. */
export function fillFromSite(site: SiteOut, times: Times): Times {
  const filled = { ...times };
  for (const [field, from, minutes] of CHAIN) {
    filled[field] = expected(site, filled[from], minutes) ?? filled[field];
  }
  return filled;
}

/**
 * Change one time. The later times that still follow the site's durations move with it;
 * a time that was set by hand stays.
 */
export function changeTime(
  site: SiteOut | undefined,
  times: Times,
  changed: TimeField,
  value: Date | null,
): Times {
  const result = { ...times, [changed]: value };
  if (!site) return result;
  for (const [field, from, minutes] of CHAIN) {
    if (field === changed) continue;
    const followed =
      times[field] === null ||
      times[field].getTime() === expected(site, times[from], minutes)?.getTime();
    if (followed) result[field] = expected(site, result[from], minutes) ?? result[field];
  }
  return result;
}

/** 195 → "3:15". */
export function formatDuration(minutes: number): string {
  return `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, "0")}`;
}

/** "3:15" or "3" → minutes. Null if it is not a length of up to 24 hours. */
export function parseDuration(text: string): number | null {
  const found = /^(\d{1,2})(?::([0-5]\d))?$/.exec(text.trim());
  if (!found) return null;
  const minutes = Number(found[1]) * 60 + Number(found[2] ?? 0);
  return minutes <= 24 * 60 ? minutes : null;
}
