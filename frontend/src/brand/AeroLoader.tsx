import { forwardRef, type HTMLAttributes } from "react";

import { LogoMark } from "./Logo";

/**
 * Mantine's `Loader` with the logo in the middle and a line turning around it. Set as the
 * default in the theme, so every loading spinner in the app is this one. Mantine gives the
 * size and color as `--loader-size` and `--loader-color`.
 */
export const AeroLoader = forwardRef<HTMLSpanElement, HTMLAttributes<HTMLSpanElement>>(
  function AeroLoader({ className, ...others }, ref) {
    return (
      <span ref={ref} className={`${className ?? ""} aero-loader`} {...others}>
        <svg className="aero-loader__ring" viewBox="0 0 100 100" aria-hidden>
          <circle
            cx="50"
            cy="50"
            r="45"
            fill="none"
            stroke="var(--loader-color)"
            strokeOpacity="0.15"
            strokeWidth="6"
          />
          <circle
            cx="50"
            cy="50"
            r="45"
            fill="none"
            stroke="var(--loader-color)"
            strokeWidth="6"
            strokeLinecap="round"
            strokeDasharray="110 173"
          />
        </svg>
        <span className="aero-loader__mark" aria-hidden>
          <LogoMark size="100%" />
        </span>
      </span>
    );
  },
);
