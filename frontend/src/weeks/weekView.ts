import { useState } from "react";

export type WeekView = "list" | "columns";

const KEY = "week-view";

/** Whether weeks are shown as a list or as columns. Remembered on this device. */
export function useWeekView(): [WeekView, (view: WeekView) => void] {
  const [view, setView] = useState<WeekView>(() =>
    localStorage.getItem(KEY) === "columns" ? "columns" : "list",
  );
  const choose = (chosen: WeekView) => {
    localStorage.setItem(KEY, chosen);
    setView(chosen);
  };
  return [view, choose];
}
