import { describe as suite, expect, it } from "vitest";

import { describe } from "./describe";

suite("the notification sentences", () => {
  it("tells of a scramble shift with the place, the day, the hours and the tool", () => {
    const { text } = describe("scramble_shift", {
      shift_id: 4,
      location: "מגן",
      report_at: "2026-12-15T13:00:00+02:00",
      end_at: "2026-12-15T20:30:00+02:00",
      tool_name: "2C",
    });

    expect(text).toBe("קפצה משמרת הזנקה באתר מגן, ביום שלישי 15.12, 13:00–20:30 (2C)");
  });

  it("tells everyone the week is out and opens the published roster", () => {
    const { text, to } = describe("week_published", { week_start: "2027-01-10" });

    expect(text).toBe("יצאה שבועית לשבוע 10–16 בינואר 2027 — התחברו לאפליקציה כדי לראות");
    expect(to).toBe("/weeks/2027-01-10/roster");
  });
});
