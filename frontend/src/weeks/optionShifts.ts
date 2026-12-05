import type { components } from "../api/schema";
import { shiftLabel } from "./priorityText";

type ShiftOut = components["schemas"]["ShiftOut"];
type OptionOut = components["schemas"]["OptionOut"];
type Missing = components["schemas"]["MissingOut"];

export function missingBy(missing: Missing[], shiftId: number) {
  return missing.filter((m) => m.shift_id === shiftId);
}

export function shiftName(shifts: ShiftOut[], id: number): string {
  const shift = shifts.find((s) => s.id === id);
  return shift ? shiftLabel(shift) : "משמרת שנוספה בינתיים";
}

/** The shifts an option says something about, by time. */
export function optionShifts(option: OptionOut, shifts: ShiftOut[]) {
  const ids = new Set([...option.placements, ...option.missing].map((entry) => entry.shift_id));
  const start = (id: number) => Date.parse(shifts.find((s) => s.id === id)?.report_at ?? "") || 0;
  return [...ids]
    .sort((a, b) => start(a) - start(b) || a - b)
    .map((id) => ({
      id,
      label: shiftName(shifts, id),
      placements: option.placements.filter((p) => p.shift_id === id),
    }));
}
