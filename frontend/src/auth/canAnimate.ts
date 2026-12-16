/** Whether to play the entrance: the browser can draw it, and the person did not ask for less motion. */
export function canAnimate(): boolean {
  if (typeof window === "undefined") return false;
  if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return false;
  try {
    // Two canvases: once a canvas has a WebGL context it can never give a 2D one.
    const gl = document.createElement("canvas");
    const flat = document.createElement("canvas");
    return !!(gl.getContext("webgl2") ?? gl.getContext("webgl")) && !!flat.getContext("2d");
  } catch {
    return false;
  }
}
