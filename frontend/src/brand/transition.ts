/**
 * Which animation the next screen change plays (see `transition.css`). The browser's view
 * transitions read it from `data-transition` on the page root while the change runs:
 *
 * - `menu`: a side-menu link. The screen slides into the menu and the new one comes out of it.
 * - `open`, the default: any other link. The old screen fades, the new one rises into place.
 * - `zoom`: an aircraft opens its logbook. Its drawing flies to the middle of the screen
 *   and grows, as if coming toward the viewer, then the logbook comes in.
 *
 * Call it from the link's click, before the navigation starts. A browser without view
 * transitions, or a person who asked for less motion, gets the new screen at once.
 */
export type TransitionKind = "menu" | "open" | "zoom";

const PLANE = "aero-plane";
// Longer than the longest animation in transition.css.
const CLEAR_AFTER_MS = 1200;

let named: HTMLElement | null = null;
let timer: ReturnType<typeof setTimeout> | undefined;

function wanted(): boolean {
  if (typeof document === "undefined" || !("startViewTransition" in document)) return false;
  return !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

/** Undo `markTransition`: the page has no transition kind and no element is named. */
export function clearTransition(): void {
  const root = document.documentElement;
  delete root.dataset.transition;
  root.style.removeProperty("--plane-dx");
  root.style.removeProperty("--plane-dy");
  if (named) named.style.removeProperty("view-transition-name");
  named = null;
  clearTimeout(timer);
  timer = undefined;
}

/** Set the animation of the screen change about to start. `plane` is the drawing to zoom. */
export function markTransition(kind: TransitionKind, plane?: HTMLElement | null): void {
  clearTransition();
  if (!wanted()) return;
  const root = document.documentElement;
  root.dataset.transition = kind;
  if (kind === "zoom" && plane) {
    // How far the drawing's middle is from the screen's middle: it flies there.
    const box = plane.getBoundingClientRect();
    root.style.setProperty("--plane-dx", `${window.innerWidth / 2 - (box.left + box.width / 2)}px`);
    root.style.setProperty("--plane-dy", `${window.innerHeight / 2 - (box.top + box.height / 2)}px`);
    plane.style.setProperty("view-transition-name", PLANE);
    named = plane;
  }
  timer = setTimeout(clearTransition, CLEAR_AFTER_MS);
}
