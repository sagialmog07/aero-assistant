/**
 * The logo's geometry, in one place: the flat SVG, the 3D model on the login screen and
 * the loading animation are all drawn from these numbers. Units: the hexagon's corners
 * are 100 from the centre; y grows downwards, as in SVG.
 */

export const LOGO_COLORS = { body: "#2f3b44", arms: "#eeeeee", accent: "#f07a3c" } as const;

export const HEX_RADIUS = 100;
export const HEX_CORNER = 22; // how far from each corner the rounding starts
export const ARM_WIDTH = 11;
export const ACCENT_WIDTH = 5;
export const DOT_RADIUS = 10;
export const ARC = { radius: 23, from: -48, to: 48 } as const; // degrees, 0 is to the right

type Point = readonly [number, number];

const radians = (degrees: number) => (degrees * Math.PI) / 180;
const toward = (from: Point, to: Point, distance: number): Point => {
  const length = Math.hypot(to[0] - from[0], to[1] - from[1]);
  const t = distance / length;
  return [from[0] + (to[0] - from[0]) * t, from[1] + (to[1] - from[1]) * t];
};

/** Six corners, pointy at the top and bottom. */
export function hexCorners(): Point[] {
  return [-90, -30, 30, 90, 150, 210].map((a) => [
    HEX_RADIUS * Math.cos(radians(a)),
    HEX_RADIUS * Math.sin(radians(a)),
  ]);
}

/** Each corner as [where the rounding starts, the corner, where it ends]. */
export function roundedCorners(): [Point, Point, Point][] {
  const corners = hexCorners();
  return corners.map((corner, i) => {
    const before = corners[(i + 5) % 6]!;
    const after = corners[(i + 1) % 6]!;
    return [toward(corner, before, HEX_CORNER), corner, toward(corner, after, HEX_CORNER)];
  });
}

/** The six snowflake arms: a stem and a fork, as line segments with round ends. */
export function armSegments(): [Point, Point][] {
  const segments: [Point, Point][] = [];
  for (const angle of [-90, -30, 30, 90, 150, 210]) {
    const unit: Point = [Math.cos(radians(angle)), Math.sin(radians(angle))];
    const at = (r: number): Point => [unit[0] * r, unit[1] * r];
    segments.push([at(38), at(78)]);
    const fork = at(60);
    for (const side of [-1, 1]) {
      const branch = radians(angle + side * 50);
      segments.push([fork, [fork[0] + Math.cos(branch) * 22, fork[1] + Math.sin(branch) * 22]]);
    }
  }
  return segments;
}

export function arcEnds(): [Point, Point] {
  const at = (deg: number): Point => [
    ARC.radius * Math.cos(radians(deg)),
    ARC.radius * Math.sin(radians(deg)),
  ];
  return [at(ARC.from), at(ARC.to)];
}

const n = (value: number) => value.toFixed(2);

/** The hexagon outline as an SVG path. */
export function hexPath(): string {
  return (
    roundedCorners()
      .map(
        ([start, corner, end], i) =>
          `${i === 0 ? "M" : "L"}${n(start[0])},${n(start[1])} Q${n(corner[0])},${n(corner[1])} ${n(end[0])},${n(end[1])}`,
      )
      .join(" ") + " Z"
  );
}

export function arcPath(): string {
  const [from, to] = arcEnds();
  return `M${n(from[0])},${n(from[1])} A${ARC.radius},${ARC.radius} 0 0 1 ${n(to[0])},${n(to[1])}`;
}
