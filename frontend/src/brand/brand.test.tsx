import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { fakeServer, openApp } from "../test/render";
import { armSegments, hexCorners, hexPath } from "./logoShape";

describe("the logo", () => {
  it("is drawn from one set of numbers: a hexagon and six forked arms", () => {
    expect(hexCorners()).toHaveLength(6);
    expect(armSegments()).toHaveLength(18);
    expect(hexPath()).toMatch(/^M.* Z$/);
  });

  it("stands flat on the login screen when the browser cannot draw it in 3D", async () => {
    // The test browser has no WebGL: the flat logo is shown, never an empty space.
    fakeServer({ "GET /auth/me": { status: 401, body: { code: "not_logged_in" } } });
    openApp("/login");

    const logo = await screen.findByRole("img", { name: "Aero-Assistant" });
    expect(logo.querySelector("svg path")).not.toBeNull();
    expect(logo.querySelector("canvas")).toBeNull();
    expect(screen.getByRole("heading", { name: "Aero-Assistant." })).toBeInTheDocument();
  });

  it("is the loading animation, with a line turning around it", async () => {
    // The server never answers, so the app stays loading.
    vi.stubGlobal("fetch", () => new Promise(() => {}));
    openApp("/");

    const loading = await screen.findByLabelText("טוען");
    expect(loading).toHaveClass("aero-loader");
    expect(loading.querySelector(".aero-loader__ring")).not.toBeNull();
    expect(loading.querySelector(".aero-loader__mark svg")).not.toBeNull();
  });
});
