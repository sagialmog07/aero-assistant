import { arcEnds, armSegments, hexPath, roundedCorners } from "../brand/logoShape";

/**
 * The first three seconds of the login screen: the logo's points appear, are joined by
 * lines, and give way to the 3D solid. Ported from the approved preview; every number is
 * the preview's. Drawn on a canvas because it is a decoration with no meaning of its own.
 */

type Pt = readonly [number, number];
const PI = Math.PI;
const WHITE = "#fcfdff";
const ORANGE = "#ff903e";
const GRAY = "#a4b1c0";

const clamp = (x: number) => Math.min(1, Math.max(0, x));
const smooth = (x: number) => x * x * (3 - 2 * x);
const e = (t: number, a: number, b: number) => smooth(clamp((t - a) / (b - a)));
const mix = (a: number, b: number, k: number) => a + (b - a) * k;
const lerp = (a: Pt, b: Pt, k: number): Pt => [mix(a[0], b[0], k), mix(a[1], b[1], k)];

const arms = armSegments();
const hex = typeof Path2D === "undefined" ? null : new Path2D(hexPath());
const edges = roundedCorners();

export type MarkFrame = {
  t: number;
  /** Window size in CSS pixels. */
  width: number;
  height: number;
  /** The logo's centre, in CSS pixels. */
  x: number;
  y: number;
  /** CSS pixels per logo unit. */
  unit: number;
  /** CSS pixels per preview pixel, for glows. */
  scale: number;
};

export function drawMark(c: CanvasRenderingContext2D, f: MarkFrame, solid: number) {
  const { t, width, height, x, y, unit, scale } = f;
  const dot = (p: Pt, radius: number, color: string, glow = 0) => {
    if (radius <= 0) return;
    c.save();
    c.fillStyle = color;
    c.shadowColor = color;
    c.shadowBlur = glow * scale;
    c.beginPath();
    c.arc(p[0], p[1], radius, 0, 2 * PI);
    c.fill();
    c.restore();
  };
  const line = (a: Pt, b: Pt, color: string, w: number) => {
    c.beginPath();
    c.moveTo(a[0], a[1]);
    c.lineTo(b[0], b[1]);
    c.strokeStyle = color;
    c.lineWidth = w;
    c.stroke();
  };

  const background = c.createRadialGradient(x, y, 0, x, y, 910 * scale);
  background.addColorStop(0, "#1b3146");
  background.addColorStop(0.53, "#0b192a");
  background.addColorStop(1, "#050c19");
  c.fillStyle = background;
  c.fillRect(0, 0, width, height);
  if (solid >= 1 || !hex) return;

  c.lineCap = "round";
  c.lineJoin = "round";
  c.save();
  c.translate(x, y);
  c.scale(unit, unit);
  const wide = e(t, 1.35, 2.7);
  c.globalAlpha = 1 - solid;
  c.fillStyle = `rgba(58,74,89,${e(t, 1.65, 2.55)})`;
  c.fill(hex);
  for (let i = 0; i < 6; i++) {
    const [a, b, d] = edges[i]!;
    const k = e(t, 0.08 + 0.045 * i, 0.47 + 0.045 * i);
    const p = e(t, 0.67 + i * 0.054, 2.23 + i * 0.054);
    const mid = lerp(lerp(a, b, 0.5), lerp(b, d, 0.5), 0.5);
    dot(mid, k * (2.15 - 1.1 * p), GRAY, 12);
    if (p > 0) {
      c.save();
      c.rotate((i * PI) / 3);
      c.beginPath();
      c.moveTo(0, -94.5);
      for (let j = 1; j <= Math.ceil(80 * p); j++) {
        const u = Math.min(j / 80, p);
        let pt: Pt;
        if (u < 0.18) {
          const v = 0.5 + (0.5 * u) / 0.18;
          const [a0, b0, h0] = edges[0]!;
          pt = lerp(lerp(a0, b0, v), lerp(b0, h0, v), v);
        } else if (u < 0.82) {
          pt = lerp(edges[0]![2], edges[1]![0], (u - 0.18) / 0.64);
        } else {
          const v = (u - 0.82) / 0.36;
          const [a1, b1, h1] = edges[1]!;
          pt = lerp(lerp(a1, b1, v), lerp(b1, h1, v), v);
        }
        c.lineTo(pt[0], pt[1]);
      }
      c.lineWidth = 1.1 + 1.3 * wide;
      c.strokeStyle = GRAY;
      c.stroke();
      c.restore();
    }
  }
  arms.forEach(([a, b], i) => {
    const j = Math.floor(i / 3);
    const start = 0.09 + j * 0.045 + (i % 3) * 0.05;
    const appear = e(t, start, start + 0.31);
    const p = e(t, 0.9 + j * 0.07, 2.19 + j * 0.07);
    const radius = (2.35 + 3.15 * wide) * appear;
    dot(b, radius, WHITE, 12 * (1 - wide));
    if (i % 3 === 0) dot(a, radius, WHITE, 10 * (1 - wide));
    if (p > 0) {
      line(b, lerp(b, a, p), WHITE, 1.65 + 9.35 * wide);
      if (i % 3 === 0) line(a, lerp(a, b, p * 0.53), WHITE, 1.65 + 9.35 * wide);
    }
  });
  const arc = e(t, 0.88, 2.22);
  dot([0, 0], (3 + 7 * e(t, 0.66, 2.2)) * e(t, 0, 0.36), ORANGE, 17);
  arcEnds().forEach((p) => dot(p, 2.5 * e(t, 0.17, 0.56), ORANGE, 12));
  if (arc) {
    c.beginPath();
    c.arc(0, 0, 23, -0.83776, -0.83776 + 1.67552 * arc);
    c.strokeStyle = ORANGE;
    c.lineWidth = 5;
    c.stroke();
  }
  c.restore();
}
