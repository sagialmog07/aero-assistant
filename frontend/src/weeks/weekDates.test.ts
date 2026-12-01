import { describe, expect, it } from "vitest";

import {
  currentWeekStart,
  formatDayHeader,
  formatWeekRange,
  nextWeekStart,
  toLocalDate,
  weekDays,
  weekStartFor,
} from "./weekDates";

describe("weekDates", () => {
  it("currentWeekStart returns a Sunday", () => {
    const [y, m, d] = currentWeekStart().split("-");
    expect(new Date(Number(y), Number(m) - 1, Number(d)).getDay()).toBe(0);
  });

  it("nextWeekStart is exactly 7 days after currentWeekStart", () => {
    const [cy, cm, cd] = currentWeekStart().split("-");
    const [ny, nm, nd] = nextWeekStart().split("-");
    const diff =
      new Date(Number(ny), Number(nm) - 1, Number(nd)).getTime() -
      new Date(Number(cy), Number(cm) - 1, Number(cd)).getTime();
    expect(diff).toBe(7 * 24 * 60 * 60 * 1000);
  });

  it("weekStartFor delegates to current and next", () => {
    expect(weekStartFor("current")).toBe(currentWeekStart());
    expect(weekStartFor("next")).toBe(nextWeekStart());
  });

  it("weekDays returns 7 days starting on Sunday", () => {
    const days = weekDays("2026-12-06"); // a Sunday
    expect(days).toHaveLength(7);
    expect(days[0]!.getDay()).toBe(0); // Sunday
    expect(days[6]!.getDay()).toBe(6); // Saturday
  });

  it("weekDays each day is consecutive", () => {
    const days = weekDays("2026-12-06");
    for (let i = 1; i < 7; i++) {
      expect(days[i]!.getDate() - days[i - 1]!.getDate()).toBe(1);
    }
  });

  it("formatWeekRange same month", () => {
    expect(formatWeekRange("2026-12-06")).toBe("6–12 בדצמבר 2026");
  });

  it("formatWeekRange spanning two months", () => {
    // 2026-11-29 to 2026-12-05
    expect(formatWeekRange("2026-11-29")).toBe("29 בנובמבר–5 בדצמבר 2026");
  });

  it("formatDayHeader shows day name and date", () => {
    // 2026-12-06 is a Sunday
    const sun = new Date(2026, 11, 6);
    expect(formatDayHeader(sun)).toBe("ראשון, 6 בדצמבר");
  });

  it("toLocalDate formats a date as YYYY-MM-DD", () => {
    const d = new Date(2026, 11, 6); // Dec 6, 2026
    expect(toLocalDate(d)).toBe("2026-12-06");
  });
});
