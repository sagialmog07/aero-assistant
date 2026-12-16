/**
 * The timing of the login screen's entrance, in seconds. The numbers come from the approved
 * preview (a 1600 x 900 canvas), so the screen can be compared with it frame by frame.
 * Positions here are in the preview's units; the screen scales them to the window.
 */

/** Everything has settled: the logo is on the left and the form is complete. */
export const SETTLED_SECONDS = 6.2;

/** The preview's logo starts to turn here, and a half turn takes 4.3 seconds. */
const TURN_START = 5.65;
const HALF_TURN_SECONDS = 4.3;
/** After the half turn the logo goes on turning, once every 9 seconds. */
const TURN_SPEED = (Math.PI * 2) / 9;

const clamp = (x: number) => Math.min(1, Math.max(0, x));
const smooth = (x: number) => x * x * (3 - 2 * x);
/** 0 before `from`, 1 after `to`, smooth in between. */
export const ease = (t: number, from: number, to: number) => smooth(clamp((t - from) / (to - from)));

export function loginTimeline(t: number) {
  const split = ease(t, 4.25, 5.55);
  const settle = ease(t, 3.05, 3.95);
  const wipe = ease(t, 4.38, 5.56);
  const row = (delay: number) => ease(t, 4.99 + delay, 5.76 + delay);
  return {
    /** The logo slides from the middle of the window to the middle of its left half. */
    split,
    /** The logo's height above the middle, in preview units. */
    lift: 49 * settle,
    /** The logo's size, relative to the preview's canvas. */
    zoom: 2.32 - 0.71 * settle - 0.24 * split,
    /** The flat drawing gives way to the 3D solid. */
    solid: ease(t, 2.57, 3.18),
    title: ease(t, 3.24, 4.04),
    wipe,
    /** The bright diagonal edge leans most halfway through. */
    lean: Math.sin(Math.PI * wipe),
    /** The user name, the password and the button appear one after the other. */
    rows: [row(0.1), row(0.2), row(0.32)] as const,
  };
}

/**
 * The 3D logo's turn about the vertical axis. A half turn first (the orange arc moves from
 * the right to the left), then it speeds up gently into a steady turn that never ends.
 */
export function turnAngle(t: number): number {
  const q = clamp((t - TURN_START) / HALF_TURN_SECONDS);
  if (q < 1) return Math.PI * smooth(q);
  const after = t - TURN_START - HALF_TURN_SECONDS;
  const ramp = 2;
  const x = Math.min(1, after / ramp);
  // The speed grows as a smooth step over `ramp` seconds; this is its integral.
  const travelled = TURN_SPEED * ramp * (x ** 3 - x ** 4 / 2) + TURN_SPEED * Math.max(0, after - ramp);
  return Math.PI + travelled;
}
