import { describe, expect, it } from "vitest";

import { menuFor } from "./menu";

const labels = (manager: boolean) =>
  menuFor(manager).flatMap((group) => group.items.map((item) => item.label));

describe("menuFor", () => {
  it("gives managers the management screens", () => {
    expect(labels(true)).toEqual(
      expect.arrayContaining(["מסך הבית", "דרישות מחלקה", "בקשות הרשמה", "משתמשים"]),
    );
  });

  it("gives workers their own screens only", () => {
    expect(labels(false)).toContain("מסך הבית");
    expect(labels(false)).toContain("האילוצים שלי");
    expect(labels(false)).not.toContain("בקשות הרשמה");
    expect(labels(false)).not.toContain("דרישות מחלקה");
  });

  it("leaves out the agent approvals when agents are switched off", () => {
    const paths = (manager: boolean, agents: boolean) =>
      menuFor(manager, agents).flatMap((group) => group.items.map((item) => item.path));
    expect(paths(true, true)).toContain("/approvals");
    expect(paths(true, false)).not.toContain("/approvals");
    expect(paths(true, false)).toContain("/audit-log");
  });

  it("groups a manager's screens under the agreed orange titles", () => {
    expect(menuFor(true).map((group) => group.title)).toEqual([
      undefined,
      "שבוע נוכחי",
      "שבוע הבא",
      "כלים נוספים",
      "ניהול פעילות",
      "ניהול",
    ]);
    const group = (title: string) =>
      menuFor(true)
        .find((g) => g.title === title)
        ?.items.map((item) => item.label);
    expect(group("שבוע נוכחי")).toEqual([
      "דרישות מחלקה",
      "תכנון שבועי",
      "אילוצי עובדים",
      "המשמרות שלי",
    ]);
    expect(group("שבוע הבא")).toEqual(["דרישות מחלקה", "תכנון שבועי", "אילוצי עובדים", "המשמרות שלי"]);
    expect(group("כלים נוספים")).toEqual(["רכבים", "לוח שנה", "היסטוריה", "בקשות חילוף"]);
    expect(group("ניהול פעילות")).toEqual(["מטוסים", "תיעודי גיחה", "דוח משמרת", "אירוע חריג"]);
    expect(group("ניהול")).toContain("ניהול מטוסים");
    expect(group("ניהול")).toContain("הגדרת כלים ואתרים");
  });

  it("gives workers the same groups without ניהול", () => {
    expect(menuFor(false).map((group) => group.title)).toEqual([
      undefined,
      "שבוע נוכחי",
      "שבוע הבא",
      "כלים נוספים",
      "ניהול פעילות",
    ]);
  });

  it("never repeats a path", () => {
    for (const manager of [true, false]) {
      const paths = menuFor(manager).flatMap((group) => group.items.map((item) => item.path));
      expect(new Set(paths).size).toBe(paths.length);
    }
  });
});
