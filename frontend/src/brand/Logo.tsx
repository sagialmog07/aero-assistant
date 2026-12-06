import {
  ACCENT_WIDTH,
  ARM_WIDTH,
  DOT_RADIUS,
  LOGO_COLORS,
  arcPath,
  armSegments,
  hexPath,
} from "./logoShape";

/** The flat logo mark. Decorative unless given a label. */
export function LogoMark({ size, label }: { size: number | string; label?: string }) {
  return (
    <svg
      viewBox="-110 -110 220 220"
      width={size}
      height={size}
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      <path d={hexPath()} fill={LOGO_COLORS.body} />
      <g stroke={LOGO_COLORS.arms} strokeWidth={ARM_WIDTH} strokeLinecap="round">
        {armSegments().map(([from, to], i) => (
          <line key={i} x1={from[0]} y1={from[1]} x2={to[0]} y2={to[1]} />
        ))}
      </g>
      <path
        d={arcPath()}
        stroke={LOGO_COLORS.accent}
        strokeWidth={ACCENT_WIDTH}
        strokeLinecap="round"
        fill="none"
      />
      <circle r={DOT_RADIUS} fill={LOGO_COLORS.accent} />
    </svg>
  );
}
