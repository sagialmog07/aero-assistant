import type { components } from "../api/schema";

type ShiftOut = components["schemas"]["ShiftOut"];
type PositionOut = components["schemas"]["PositionOut"];
type CancelLabel = components["schemas"]["CancelLabel"];

/** The server decides the label from how long before the report time it was cancelled. */
export const CANCEL_LABEL: Record<CancelLabel, string> = {
  within_12: "ביטול 12",
  within_24: "ביטול 24",
  cancelled: "מבוטלת",
};

/** The kinds a manager chooses from when cancelling (D34), in the order shown. */
export const CANCEL_KINDS: CancelLabel[] = ["within_12", "within_24", "cancelled"];

export const CANCEL_KIND_LABEL: Record<CancelLabel, string> = {
  within_12: "ביטול 12",
  within_24: "ביטול 24",
  cancelled: "אחר",
};

/** Who was on this position when the shift was cancelled. */
export function cancelledWorker(shift: ShiftOut, position: PositionOut) {
  return shift.cancellation?.workers.find(
    (w) => w.job_role === position.job_role && w.position === position.position,
  );
}

/** Whether this person was on the shift, now or before it was cancelled. */
export function wasOn(shift: ShiftOut, employeeId: number | null | undefined) {
  if (employeeId == null) return false;
  return (
    shift.positions.some((p) => p.person?.employee_id === employeeId) ||
    (shift.cancellation?.workers.some((w) => w.employee_id === employeeId) ?? false)
  );
}
