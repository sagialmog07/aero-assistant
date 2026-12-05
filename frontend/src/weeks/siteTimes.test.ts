import { describe, expect, it } from "vitest";

import { changeTime, fillFromSite, formatDuration, parseDuration, type Times } from "./siteTimes";

const MAGEN = {
  id: 1,
  version: 1,
  name: "מגן",
  to_takeoff_minutes: 180,
  flight_minutes: 540,
  to_end_minutes: 180,
  retired: false,
};

const at = (day: number, hour: number) => new Date(2027, 0, day, hour);
const EMPTY: Times = { report_at: null, takeoff_at: null, landing_at: null, end_at: null };

describe("a shift's times at a site", () => {
  it("are filled from the report time", () => {
    expect(changeTime(MAGEN, EMPTY, "report_at", at(12, 11))).toEqual({
      report_at: at(12, 11),
      takeoff_at: at(12, 14),
      landing_at: at(12, 23),
      end_at: at(13, 2),
    });
  });

  it("move after a late takeoff", () => {
    const filled = changeTime(MAGEN, EMPTY, "report_at", at(12, 11));

    expect(changeTime(MAGEN, filled, "takeoff_at", at(12, 15))).toEqual({
      report_at: at(12, 11),
      takeoff_at: at(12, 15),
      landing_at: at(13, 0),
      end_at: at(13, 3),
    });
  });

  it("keep what was set by hand when the report time moves", () => {
    const filled = changeTime(MAGEN, EMPTY, "report_at", at(12, 11));
    const byHand = changeTime(MAGEN, filled, "takeoff_at", at(12, 16));

    const moved = changeTime(MAGEN, byHand, "report_at", at(12, 10));

    expect(moved.takeoff_at).toEqual(at(12, 16));
    expect(moved.end_at).toEqual(at(13, 4));
  });

  it("can be counted again from the site", () => {
    const byHand: Times = { ...EMPTY, report_at: at(12, 11), takeoff_at: at(12, 20) };

    expect(fillFromSite(MAGEN, byHand).takeoff_at).toEqual(at(12, 14));
  });

  it("are not touched without a site", () => {
    expect(changeTime(undefined, EMPTY, "report_at", at(12, 11)).takeoff_at).toBeNull();
  });
});

describe("durations", () => {
  it("are written as hours and minutes", () => {
    expect(formatDuration(195)).toBe("3:15");
    expect(parseDuration("3:15")).toBe(195);
    expect(parseDuration("9")).toBe(540);
  });

  it.each(["", "3:75", "25:00", "abc", "-1"])("refuses %j", (text) => {
    expect(parseDuration(text)).toBeNull();
  });
});
