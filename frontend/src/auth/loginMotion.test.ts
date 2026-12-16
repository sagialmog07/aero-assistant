import { Box3, Mesh, TubeGeometry, Vector3 } from "three";
import { afterEach, describe, expect, it, vi } from "vitest";

import { canAnimate } from "./canAnimate";
import { SETTLED_SECONDS, loginTimeline, turnAngle } from "./loginTimeline";
import { buildLogo } from "../brand/logoModel";

it("turns half way in the preview's 4.3 seconds, then keeps turning", () => {
  expect(turnAngle(0)).toBe(0);
  expect(turnAngle(5.65)).toBe(0);
  expect(turnAngle(5.65 + 4.3)).toBeCloseTo(Math.PI);
  let before = turnAngle(10);
  for (const t of [11, 12, 15, 30]) {
    const now = turnAngle(t);
    expect(now).toBeGreaterThan(before); // never stops, never goes back
    before = now;
  }
  // No jump where the preview ends: the speed is small just after the half turn.
  expect(turnAngle(9.96) - turnAngle(9.95)).toBeLessThan(0.001);
});

it("slides the logo to the left half and shows the form by the time it settles", () => {
  const start = loginTimeline(0);
  expect(start).toMatchObject({ split: 0, solid: 0, title: 0, wipe: 0 });
  expect(start.rows).toEqual([0, 0, 0]);
  const end = loginTimeline(SETTLED_SECONDS);
  expect(end).toMatchObject({ split: 1, solid: 1, title: 1, wipe: 1, lean: expect.closeTo(0) });
  expect(end.rows).toEqual([1, 1, 1]);
  // The edge leans most halfway.
  expect(loginTimeline(4.97).lean).toBeGreaterThan(0.99);
});

it("shows the arc on the left after half a turn", () => {
  const logo = buildLogo();
  try {
    for (const side of [1, -1]) {
      logo.group.rotation.y = side === 1 ? 0 : turnAngle(5.65 + 4.3);
      logo.group.updateMatrixWorld();
      const face = logo.group.children.find((child) => child.position.z * side > 0)!;
      const arc = face.children.find(
        (child) => child instanceof Mesh && child.geometry instanceof TubeGeometry,
      )!;
      const point = new Box3().setFromObject(arc).getCenter(new Vector3());
      expect(point.x * side).toBeGreaterThan(0);
    }
  } finally {
    logo.dispose();
  }
});

describe("canAnimate", () => {
  const matchMedia = window.matchMedia;
  afterEach(() => {
    vi.restoreAllMocks();
    window.matchMedia = matchMedia;
  });

  it("is true when the browser has both WebGL and 2D, each on its own canvas", () => {
    // A real canvas never gives a 2D context after a WebGL one: the fake does the same.
    vi.spyOn(document, "createElement").mockImplementation(() => {
      let kind: string | null = null;
      return {
        getContext: (type: string) => {
          if (kind && kind !== type && !(kind.startsWith("webgl") && type.startsWith("webgl"))) return null;
          kind = type;
          return {};
        },
      } as unknown as HTMLElement;
    });
    window.matchMedia = (() => ({ matches: false })) as unknown as typeof window.matchMedia;
    expect(canAnimate()).toBe(true);
  });
});
