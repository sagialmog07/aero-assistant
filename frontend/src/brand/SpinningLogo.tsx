import { lazy, Suspense, useCallback, useState } from "react";

import { LogoMark } from "./Logo";

const LogoScene = lazy(() => import("./LogoScene"));

/** Whether to draw the turning 3D logo: the browser can, and the person did not ask for
 * less motion. Otherwise the flat logo. */
function canTurn(): boolean {
  if (typeof window === "undefined") return false;
  if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return false;
  try {
    const canvas = document.createElement("canvas");
    return !!(canvas.getContext("webgl2") ?? canvas.getContext("webgl"));
  } catch {
    return false;
  }
}

/** The big logo of the login screen. */
export function SpinningLogo({ size }: { size: number | string }) {
  const [turning, setTurning] = useState(canTurn);
  const stop = useCallback(() => setTurning(false), []);
  const flat = <LogoMark size="62%" />;

  return (
    <div
      role="img"
      aria-label="Aero-Assistant"
      style={{
        position: "relative",
        width: size,
        height: size,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
      }}
    >
      {turning ? (
        <Suspense fallback={flat}>
          <LogoScene onFail={stop} />
        </Suspense>
      ) : (
        flat
      )}
    </div>
  );
}
