import { describe, expect, it } from "vitest";

import {
  addWeeks,
  currentWeekStart,
  formatDayHeader,
  formatWeekRange,
  nextWeekStart,
  toLocalDate,
  isPastWeek,
  israelDay,
  weekDays,
  weekFrom,
  weekOf,
  weekSegment,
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

describe("weeks in the address", () => {
  it("reads current, next and the date of a Sunday", () => {
    expect(weekFrom("current", "next")).toBe(currentWeekStart());
    expect(weekFrom("next", "current")).toBe(nextWeekStart());
    expect(weekFrom("2027-01-10", "current")).toBe("2027-01-10");
  });

  it.each(["2027-01-11", "2027-02-31", "abc", "1999-01-03", undefined])(
    "falls back for %s",
    (which) => {
      expect(weekFrom(which, "current")).toBe(currentWeekStart());
    },
  );

  it("writes this and next week by name, others by date", () => {
    expect(weekSegment(currentWeekStart())).toBe("current");
    expect(weekSegment(nextWeekStart())).toBe("next");
    expect(weekSegment("2027-01-10")).toBe("2027-01-10");
  });

  it("moves between weeks across a month and a year", () => {
    expect(addWeeks("2026-12-27", 1)).toBe("2027-01-03");
    expect(addWeeks("2027-03-07", -1)).toBe("2027-02-28");
  });

  it("finds a week's Sunday and knows a week that ended", () => {
    expect(weekOf("2027-01-16")).toBe("2027-01-10");
    expect(isPastWeek(addWeeks(currentWeekStart(), -1))).toBe(true);
    expect(isPastWeek(currentWeekStart())).toBe(false);
  });
});

describe("days are Israel's days", () => {
  it("whatever zone the device is in", () => {
    expect(israelDay("2027-01-09T23:30:00+02:00")).toBe("2027-01-09");
    expect(israelDay("2027-01-09T22:30:00Z")).toBe("2027-01-10");
    expect(israelDay("2027-07-09T20:59:00Z")).toBe("2027-07-09");
    expect(israelDay("2027-07-09T21:00:00Z")).toBe("2027-07-10");
  });
});
