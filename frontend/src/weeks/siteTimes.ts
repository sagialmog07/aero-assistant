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

/** When to be at the office for this takeoff. */
function reportFor(site: SiteOut, takeoff: Date | null) {
  return takeoff ? new Date(takeoff.getTime() - site.to_takeoff_minutes * 60_000) : null;
}

const NOTHING: ReadonlySet<TimeField> = new Set();

/**
 * All the times from the site's durations. A takeoff or landing the manager typed is what
 * the client needs, so it stays: arrival at the office is counted back from the takeoff,
 * and the end forward from the landing. Without a typed takeoff, everything is counted
 * from the arrival.
 */
export function fillFromSite(
  site: SiteOut,
  times: Times,
  typed: ReadonlySet<TimeField> = NOTHING,
): Times {
  const filled = { ...times };
  const fromTakeoff = times.takeoff_at !== null && (typed.has("takeoff_at") || !times.report_at);
  if (fromTakeoff && !(typed.has("report_at") && times.report_at)) {
    filled.report_at = reportFor(site, times.takeoff_at);
  }
  for (const [field, from, minutes] of CHAIN) {
    const keep =
      (field === "takeoff_at" && fromTakeoff) ||
      (field === "landing_at" && typed.has(field) && times[field] !== null);
    if (!keep) filled[field] = expected(site, filled[from], minutes) ?? filled[field];
  }
  return filled;
}

/**
 * Change one time. Times that still follow the site's durations move with it: after the
 * takeoff, also the arrival before it. A time that was typed, or no longer follows, stays.
 */
export function changeTime(
  site: SiteOut | undefined,
  times: Times,
  changed: TimeField,
  value: Date | null,
  typed: ReadonlySet<TimeField> = NOTHING,
): Times {
  const result = { ...times, [changed]: value };
  if (!site) return result;
  const free = (field: TimeField, followedValue: Date | null) =>
    field !== changed &&
    !typed.has(field) &&
    (times[field] === null || times[field].getTime() === followedValue?.getTime());
  if (changed === "takeoff_at" && free("report_at", reportFor(site, times.takeoff_at))) {
    result.report_at = reportFor(site, value) ?? result.report_at;
  }
  for (const [field, from, minutes] of CHAIN) {
    if (free(field, expected(site, times[from], minutes))) {
      result[field] = expected(site, result[from], minutes) ?? result[field];
    }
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
