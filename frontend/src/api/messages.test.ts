import { describe, expect, it } from "vitest";

import { ApiProblem } from "./client";
import { messageFor, messages } from "./messages";

describe("messageFor", () => {
  it("gives the Hebrew text of a known code", () => {
    expect(messageFor(new ApiProblem(409, "stale_data"))).toBe(messages.stale_data);
  });

  it("falls back to a general message for an unknown code", () => {
    expect(messageFor(new ApiProblem(418, "something_new"))).toBe(messages.http_error);
  });

  it("lists what a weak password is missing", () => {
    const problem = new ApiProblem(422, "weak_password", {
      problems: ["too short", "no symbol"],
    });

    expect(messageFor(problem)).toBe(`${messages.weak_password}. חסר: לפחות 10 תווים, סימן (למשל ! או -)`);
  });

  it("explains a request that never reached the server", () => {
    expect(messageFor(new TypeError("Failed to fetch"))).toContain("אין חיבור לשרת");
  });
});
