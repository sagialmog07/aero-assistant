import type { components } from "../api/schema";

type ShiftVehicleOut = components["schemas"]["ShiftVehicleOut"];

export const MAX_VEHICLES = 10;

export interface VehicleRow {
  vehicle_id: string | null;
  note: string;
}

export const emptyRow = (): VehicleRow => ({ vehicle_id: null, note: "" });

export function rowsOf(vehicles: ShiftVehicleOut[]): VehicleRow[] {
  return vehicles.map((v) => ({
    vehicle_id: v.vehicle_id === null ? null : String(v.vehicle_id),
    note: v.note ?? "",
  }));
}

/** True when every row names a vehicle, and there is at least one. */
export function allChosen(rows: VehicleRow[]): boolean {
  return rows.length > 0 && rows.every((row) => row.vehicle_id !== null);
}

export function vehiclesBody(rows: VehicleRow[]) {
  return rows.map((row) => ({ vehicle_id: Number(row.vehicle_id), note: row.note }));
}
