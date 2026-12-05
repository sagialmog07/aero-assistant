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

    const typed = new Set(["report_at"] as const);
    expect(changeTime(MAGEN, filled, "takeoff_at", at(12, 15), typed)).toEqual({
      report_at: at(12, 11),
      takeoff_at: at(12, 15),
      landing_at: at(13, 0),
      end_at: at(13, 3),
    });
  });

  it("keep what was set by hand when the report time moves", () => {
    const filled = changeTime(MAGEN, EMPTY, "report_at", at(12, 11));
    const arrival = new Set(["report_at"] as const);
    const byHand = changeTime(MAGEN, filled, "takeoff_at", at(12, 16), arrival);

    const both = new Set(["report_at", "takeoff_at"] as const);
    const moved = changeTime(MAGEN, byHand, "report_at", at(12, 10), both);

    expect(moved.takeoff_at).toEqual(at(12, 16));
    expect(moved.end_at).toEqual(at(13, 4));
  });

  it("can be counted again from the site", () => {
    const byHand: Times = { ...EMPTY, report_at: at(12, 11), takeoff_at: at(12, 20) };

    expect(fillFromSite(MAGEN, byHand).takeoff_at).toEqual(at(12, 14));
  });

  it("are counted back from a typed takeoff", () => {
    expect(changeTime(MAGEN, EMPTY, "takeoff_at", at(12, 14))).toEqual({
      report_at: at(12, 11),
      takeoff_at: at(12, 14),
      landing_at: at(12, 23),
      end_at: at(13, 2),
    });
  });

  it("keep the client's takeoff and landing", () => {
    const typed = new Set(["takeoff_at", "landing_at"] as const);
    const needed: Times = { ...EMPTY, takeoff_at: at(12, 14), landing_at: at(12, 20) };

    expect(fillFromSite(MAGEN, needed, typed)).toEqual({
      report_at: at(12, 11),
      takeoff_at: at(12, 14),
      landing_at: at(12, 20),
      end_at: at(12, 23),
    });
    // An earlier arrival on a traffic day moves neither.
    const filled = fillFromSite(MAGEN, needed, typed);
    expect(changeTime(MAGEN, filled, "report_at", at(12, 10), typed)).toEqual({
      ...filled,
      report_at: at(12, 10),
    });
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
