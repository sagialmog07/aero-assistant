import { describe, expect, it } from "vitest";

import { menuFor } from "./menu";

const labels = (manager: boolean) =>
  menuFor(manager).flatMap((group) => group.items.map((item) => item.label));

describe("menuFor", () => {
  it("gives managers the management screens", () => {
    expect(labels(true)).toEqual(
      expect.arrayContaining(["מסך הבית", "דרישות לקוח", "בקשות הרשמה", "משתמשים"]),
    );
  });

  it("gives workers their own screens only", () => {
    expect(labels(false)).toContain("האילוצים שלי");
    expect(labels(false)).not.toContain("בקשות הרשמה");
    expect(labels(false)).not.toContain("דרישות לקוח");
  });

  it("never repeats a path", () => {
    for (const manager of [true, false]) {
      const paths = menuFor(manager).flatMap((group) => group.items.map((item) => item.path));
      expect(new Set(paths).size).toBe(paths.length);
    }
  });
});
