import { useMediaQuery } from "@mantine/hooks";
import { lazy, Suspense, useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { LogoMark } from "../brand/Logo";
import { LOGO_COLORS } from "../brand/logoShape";
import { drawMark } from "./loginMark";
import { SETTLED_SECONDS, loginTimeline, turnAngle } from "./loginTimeline";

const LogoScene = lazy(() => import("../brand/LogoScene"));

/** The logo's box is drawn at its biggest and scaled down, so it stays sharp. */
const MAX_ZOOM = 2.32;
const LOGO_UNITS = 237.4; // how much of the preview the 3D render covers
const TITLE = "Aero-Assistant.";

/** Whether to play the entrance: the browser can draw it, and the person did not ask for less motion. */
function canAnimate(): boolean {
  if (typeof window === "undefined") return false;
  if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return false;
  try {
    const canvas = document.createElement("canvas");
    return !!(canvas.getContext("webgl2") ?? canvas.getContext("webgl")) && !!canvas.getContext("2d");
  } catch {
    return false;
  }
}

/**
 * A clock that starts when the screen opens and can be moved forward to the settled
 * moment, to skip the entrance.
 */
class EntranceClock {
  private readonly start = performance.now();
  private offset: number;

  constructor(animate: boolean) {
    this.offset = animate ? 0 : SETTLED_SECONDS;
  }

  now = (): number => (performance.now() - this.start) / 1000 + this.offset;

  skip = (): void => {
    const remaining = SETTLED_SECONDS - this.now();
    if (remaining > 0) this.offset += remaining;
  };
}

function useClock(animate: boolean): EntranceClock {
  return useState(() => new EntranceClock(animate))[0];
}

/**
 * The login screen's layout and entrance. On the left the logo and the name, on the right
 * the form. On a wide window the logo first fills the screen alone, builds itself from
 * points and lines, turns solid, and slides to the left while the form's panel sweeps in
 * from the right. On a narrow window the logo sits above the form and nothing is staged.
 */
export function LoginStage({ children }: { children: ReactNode }) {
  const compact = useMediaQuery("(max-width: 50em), (max-aspect-ratio: 1/1)", false, {
    getInitialValueInEffect: false,
  });
  return compact ? <Compact>{children}</Compact> : <Wide>{children}</Wide>;
}

function Turning({
  clock,
  failed,
  onFail,
}: {
  clock: () => number;
  failed: boolean;
  onFail: () => void;
}) {
  const flat = (
    <div className="login-flat">
      <LogoMark size="92.7%" />
    </div>
  );
  if (failed) return flat;
  return (
    <Suspense fallback={flat}>
      <LogoScene onFail={onFail} clock={clock} angleAt={turnAngle} />
    </Suspense>
  );
}

function Compact({ children }: { children: ReactNode }) {
  const animate = useState(canAnimate)[0];
  const clock = useClock(animate);
  const [failed, setFailed] = useState(!animate);
  const fail = useCallback(() => setFailed(true), []);
  return (
    <div className="login-compact">
      <div className="login-compact-top">
        <div className="login-compact-logo" role="img" aria-label="Aero-Assistant">
          <Turning clock={clock.now} failed={failed} onFail={fail} />
        </div>
        <h1 className="login-compact-title">{TITLE}</h1>
      </div>
      <div className="login-compact-form">{children}</div>
    </div>
  );
}

function Wide({ children }: { children: ReactNode }) {
  const animate = useState(canAnimate)[0];
  const clock = useClock(animate);
  const [failed, setFailed] = useState(!animate);
  const fail = useCallback(() => setFailed(true), []);

  const root = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const logo = useRef<HTMLDivElement>(null);
  const titleClip = useRef<HTMLDivElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const orange = useRef<HTMLDivElement>(null);
  const light = useRef<HTMLDivElement>(null);
  const gray = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = root.current;
    const bg = canvas.current;
    if (!el || !bg) return;
    const ctx = bg.getContext("2d");
    let frame = 0;
    let settled = false;

    const apply = (t: number) => {
      const width = el.clientWidth;
      const height = el.clientHeight;
      if (!width || !height) return;
      const unit = Math.min(width / 1600, height / 900); // one preview pixel
      const k = loginTimeline(t);
      const x = width / 2 - (width / 4) * k.split;
      const y = height / 2 - k.lift * unit;
      const px = (previewY: number) => height / 2 + (previewY - 450) * unit;

      if (ctx) {
        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        if (bg.width !== Math.round(width * dpr) || bg.height !== Math.round(height * dpr)) {
          bg.width = Math.round(width * dpr);
          bg.height = Math.round(height * dpr);
        }
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        drawMark(ctx, { t, width, height, x, y, unit: k.zoom * unit, scale: unit }, k.solid);
      }

      const box = logo.current;
      if (box) {
        const size = LOGO_UNITS * MAX_ZOOM * unit;
        box.style.width = box.style.height = `${size}px`;
        box.style.transform = `translate(${x - size / 2}px, ${y - size / 2}px) scale(${k.zoom / MAX_ZOOM})`;
        box.style.opacity = String(k.solid);
      }

      const clip = titleClip.current;
      const text = title.current;
      if (clip && text) {
        clip.style.left = `${x - 330 * unit}px`;
        clip.style.top = `${px(585 - 25 * k.split)}px`;
        clip.style.width = `${660 * unit}px`;
        clip.style.height = `${100 * unit}px`;
        text.style.top = `${(-9 - 7 * k.split + 82 * (1 - k.title)) * unit}px`;
        text.style.height = text.style.lineHeight = `${100 * unit}px`;
        text.style.fontSize = `${(56 - 7 * k.split) * unit}px`;
        text.style.letterSpacing = `${unit}px`;
        text.style.opacity = String(k.title);
      }

      // The panel: a gray slab whose left edge starts off screen and ends at the middle,
      // leaning at first, with a bright orange edge that straightens and disappears.
      const edge = 1690 - 890 * k.wipe;
      const tilt = 246 * k.lean;
      const polygon = (shift: number) => {
        const x0 = ((edge + tilt + shift) / 1600) * 100;
        const x1 = ((edge - tilt + shift) / 1600) * 100;
        return `polygon(${x0}% 0, 100% 0, 100% 100%, ${x1}% 100%)`;
      };
      const layers: [HTMLDivElement | null, number][] = [
        [orange.current, -37 * k.lean],
        [light.current, -10 * k.lean],
        [gray.current, 0],
      ];
      for (const [layer, shift] of layers) {
        if (!layer) continue;
        layer.style.clipPath = polygon(shift);
        layer.style.visibility = k.wipe > 0 ? "visible" : "hidden";
      }

      el.querySelectorAll<HTMLElement>("[data-row]").forEach((row) => {
        const a = k.rows[Number(row.dataset.row)] ?? 1;
        row.style.opacity = String(a);
        row.style.transform = a < 1 ? `translateX(${65 * (1 - a) * unit}px)` : "";
      });
      return t >= SETTLED_SECONDS;
    };

    const tick = () => {
      settled = apply(clock.now()) ?? false;
      if (!settled) frame = requestAnimationFrame(tick);
    };
    tick();

    const onResize = () => apply(Math.min(clock.now(), SETTLED_SECONDS));
    const observer = new ResizeObserver(() => {
      onResize();
      if (settled) apply(SETTLED_SECONDS);
    });
    observer.observe(el);

    // Any touch of the keyboard or the pointer, or a focus in the form, skips the entrance.
    const skip = () => clock.skip();
    window.addEventListener("pointerdown", skip);
    window.addEventListener("keydown", skip);
    el.addEventListener("focusin", skip);
    el.addEventListener("input", skip);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener("pointerdown", skip);
      window.removeEventListener("keydown", skip);
      el.removeEventListener("focusin", skip);
      el.removeEventListener("input", skip);
    };
  }, [clock]);

  return (
    <div ref={root} className="login-root">
      <canvas ref={canvas} className="login-bg" aria-hidden="true" />
      <div ref={titleClip} className="login-title-clip">
        <h1 ref={title} className="login-title">
          {TITLE}
        </h1>
      </div>
      <div ref={logo} className="login-logo" role="img" aria-label="Aero-Assistant">
        <Turning clock={clock.now} failed={failed} onFail={fail} />
      </div>
      <div ref={orange} className="login-wipe" style={{ background: LOGO_COLORS.accent }} />
      <div ref={light} className="login-wipe" style={{ background: "#f7bd9d" }} />
      <div ref={gray} className="login-wipe login-panel">
        <div className="login-form-wrap">{children}</div>
      </div>
    </div>
  );
}
