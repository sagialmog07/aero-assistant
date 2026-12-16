import type { ReactNode } from "react";

/**
 * The aircraft drawings. Orbiter 2 and Orbiter 3 are outlines of the two flying wings; the
 * small plane and take-off icons stand in for a plane in titles and for a flight.
 * All are drawn with the current text color, so a caller sets the color with `color`.
 */

interface Props {
  size?: number;
  color?: string;
  title?: string;
}

function Svg({
  viewBox,
  width,
  height,
  color,
  title,
  children,
}: {
  viewBox: string;
  width: number;
  height: number;
  color?: string;
  title?: string;
  children: ReactNode;
}) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox={viewBox}
      width={width}
      height={height}
      style={{ color, flex: "none" }}
      role={title ? "img" : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
    >
      {children}
    </svg>
  );
}

/** Orbiter 2 (tool 2C): a flying wing with a fin on top. `size` is the width. */
export function OrbiterTwoIcon({ size = 56, color = "currentColor", title }: Props) {
  return (
    <Svg viewBox="0 0 1024 520" width={size} height={(size * 520) / 1024} color={color} title={title}>
      <path
        d="M 512 12 C 522 12 528 20 528 32 L 534 104 C 535 118 544 122 552 127 L 962 366 C 980 378 985 396 988 412 L 1008 510 L 988 474 C 978 456 970 446 958 440 L 580 292 C 560 285 546 288 543 306 L 530 468 C 528 482 520 492 512 492 C 504 492 496 482 494 468 L 481 306 C 478 288 464 285 444 292 L 66 440 C 54 446 46 456 36 474 L 16 510 L 36 412 C 39 396 44 378 62 366 L 472 127 C 480 122 489 118 490 104 L 496 32 C 496 20 502 12 512 12 Z"
        fill="none"
        stroke="currentColor"
        strokeWidth={14}
        strokeLinejoin="round"
        strokeLinecap="round"
      />
    </Svg>
  );
}

/** Orbiter 3 (tool 3B): a flying wing with a small tail and nose. `size` is the width. */
export function OrbiterThreeIcon({ size = 56, color = "currentColor", title }: Props) {
  return (
    <Svg viewBox="0 0 1024 450" width={size} height={(size * 450) / 1024} color={color} title={title}>
      <path
        d="M 512 16 C 526 16 536 28 540 42 L 598 52 C 618 56 626 68 624 78 C 622 85 612 84 606 84 L 548 77 C 546 100 560 116 586 127 L 962 296 C 984 306 990 322 992 344 L 1008 436 L 990 374 C 986 362 978 360 968 356 L 662 240 L 580 240 C 548 262 530 300 522 322 L 566 322 C 574 322 574 334 566 334 L 512 334 L 458 334 C 450 334 450 322 458 322 L 502 322 C 494 300 476 262 444 240 L 362 240 L 56 356 C 46 360 38 362 34 374 L 16 436 L 32 344 C 34 322 40 306 62 296 L 438 127 C 464 116 478 100 476 77 L 418 84 C 412 84 402 85 400 78 C 398 68 406 56 426 52 L 484 42 C 488 28 498 16 512 16 Z"
        fill="none"
        stroke="currentColor"
        strokeWidth={14}
        strokeLinejoin="round"
        strokeLinecap="round"
      />
    </Svg>
  );
}

/** A plane, for titles. */
export function OrbiterPlaneIcon({ size = 24, color = "#BF3A15", title }: Props) {
  return (
    <Svg viewBox="0 0 24 24" width={size} height={size} color={color} title={title}>
      <g fill="none" stroke="currentColor" strokeWidth={1.4} strokeLinejoin="round" strokeLinecap="round">
        <path d="M19.65 12.00 C19.65 12.69 18.75 13.10 17.51 13.16 L15.82 13.21 C15.15 13.24 14.88 13.38 14.56 13.79 L9.41 21.52 C8.94 22.18 8.17 22.38 7.05 22.41 L4.35 22.45 C5.25 22.28 5.65 22.07 5.97 21.52 L9.41 15.45 L9.41 14.07 C8.96 13.31 7.95 12.69 6.60 12.00 C7.95 11.31 8.96 10.69 9.41 9.93 L9.41 8.55 L5.97 2.48 C5.65 1.93 5.25 1.72 4.35 1.55 L7.05 1.59 C8.17 1.62 8.94 1.82 9.41 2.48 L14.56 10.21 C14.88 10.62 15.15 10.76 15.82 10.79 L17.51 10.84 C18.75 10.90 19.65 11.31 19.65 12.00Z" />
        <path d="M16.95 13.21 L16.50 15.11 M16.95 10.79 L16.50 8.89" />
      </g>
    </Svg>
  );
}

/** A flight taking off, on a soft tile. */
export function OrbiterTakeoffIcon({ size = 36, color = "#632109", title }: Props) {
  return (
    <Svg viewBox="0 0 36 36" width={size} height={size} color={color} title={title}>
      <rect width="36" height="36" rx="11" fill="#FFE4D1" />
      <g fill="none" stroke="currentColor" strokeWidth={1.35} strokeLinejoin="round" strokeLinecap="round">
        <path d="M19.78 9.17 C20.41 9.35 20.57 10.19 20.33 11.21 L19.99 12.59 C19.86 13.15 19.92 13.40 20.22 13.77 L26.02 19.96 C26.51 20.51 26.51 21.18 26.27 22.10 L25.68 24.30 C25.74 23.53 25.65 23.15 25.22 22.75 L20.52 18.38 L19.27 18.02 C18.48 18.19 17.68 18.85 16.74 19.77 C16.43 18.49 16.11 17.51 15.52 16.95 L14.27 16.59 L7.97 17.80 C7.40 17.92 7.12 18.19 6.76 18.88 L7.43 16.70 C7.71 15.79 8.07 15.22 8.78 15.01 L16.97 12.83 C17.42 12.69 17.61 12.50 17.79 11.96 L18.23 10.61 C18.57 9.62 19.16 8.99 19.78 9.17Z" />
        <path d="M20.25 11.68 L21.86 12.54 M18.05 11.05 L16.24 10.92" />
        <path d="M9.5 27.5H26.5" />
      </g>
    </Svg>
  );
}

/** The drawing of an aircraft's type: 2C is Orbiter 2 and 3B is Orbiter 3. Others get a plain plane. */
export function AircraftIcon({
  tool,
  size = 56,
  color,
  title,
}: Props & { tool: string }) {
  if (tool === "2C") return <OrbiterTwoIcon size={size} color={color} title={title} />;
  if (tool === "3B") return <OrbiterThreeIcon size={size} color={color} title={title} />;
  return <OrbiterPlaneIcon size={size * 0.6} color={color} title={title} />;
}
