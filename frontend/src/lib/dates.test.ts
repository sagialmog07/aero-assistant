import { describe, expect, it } from "vitest";

import { formatDateTime } from "./dates";

describe("formatDateTime", () => {
  it("shows Israel time, whatever zone the value is in", () => {
    expect(formatDateTime("2027-01-10T06:30:00Z")).toBe("10.1.2027 08:30");
  });

  it("follows the summer clock", () => {
    expect(formatDateTime("2027-07-10T06:30:00Z")).toBe("10.7.2027 09:30");
  });
});
