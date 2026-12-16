import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { clearTransition, markTransition } from "./transition";

const root = document.documentElement;

function reducedMotion(asked: boolean) {
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({ matches: asked, addEventListener() {}, removeEventListener() {} })),
  );
}

describe("screen transitions", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    Object.assign(document, { startViewTransition: vi.fn() });
    reducedMotion(false);
  });
  afterEach(() => {
    clearTransition();
    delete (document as { startViewTransition?: unknown }).startViewTransition;
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it("sets the kind for the coming change and clears it afterwards", () => {
    markTransition("menu");
    expect(root.dataset.transition).toBe("menu");

    vi.advanceTimersByTime(1200);
    expect(root.dataset.transition).toBeUndefined();
  });

  it("names the aircraft's drawing and tells it how far the middle of the screen is", () => {
    const drawing = document.createElement("div");
    drawing.getBoundingClientRect = () => ({ left: 100, top: 50, width: 96, height: 96 }) as DOMRect;
    window.innerWidth = 1000;
    window.innerHeight = 800;

    markTransition("zoom", drawing);

    expect(root.dataset.transition).toBe("zoom");
    expect(drawing.style.getPropertyValue("view-transition-name")).toBe("aero-plane");
    expect(root.style.getPropertyValue("--plane-dx")).toBe("352px");
    expect(root.style.getPropertyValue("--plane-dy")).toBe("302px");
    vi.advanceTimersByTime(1200);
    expect(drawing.style.getPropertyValue("view-transition-name")).toBe("");
    expect(root.style.getPropertyValue("--plane-dx")).toBe("");
  });

  it("a second change takes the name off the first drawing", () => {
    const first = document.createElement("div");
    markTransition("zoom", first);
    markTransition("open");

    expect(first.style.getPropertyValue("view-transition-name")).toBe("");
    expect(root.dataset.transition).toBe("open");
  });

  it("does nothing for a person who asked for less motion, or a browser without transitions", () => {
    reducedMotion(true);
    markTransition("zoom", document.createElement("div"));
    expect(root.dataset.transition).toBeUndefined();

    reducedMotion(false);
    delete (document as { startViewTransition?: unknown }).startViewTransition;
    markTransition("menu");
    expect(root.dataset.transition).toBeUndefined();
  });
});
