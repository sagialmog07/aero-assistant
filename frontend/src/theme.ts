import {
  ActionIcon,
  Badge,
  Button,
  Card,
  Loader,
  Modal,
  Paper,
  createTheme,
} from "@mantine/core";

import { AeroLoader } from "./brand/AeroLoader";

/**
 * Visual tokens from the Stitch design system ("ShiftFlow"): warm orange on cream,
 * Noto Sans Hebrew, border-based cards instead of shadows, two radius sizes (12px for
 * controls, 20px for cards/tables). Wording and screen structure are NOT part of this —
 * every Hebrew string and component tree stays exactly as built; only look changes here.
 */

// Anchored to the design doc's light-mode primary (#C2410C at shade 6, Mantine's own
// default primaryShade for light mode) and primary-container (#FFE0C8).
const orange: readonly [string, string, string, string, string, string, string, string, string, string] = [
  "#FFF4EB",
  "#FFE8D6",
  "#FFE0C8",
  "#FDBA74",
  "#F08B3C",
  "#D9661A",
  "#C2410C",
  "#9A3412",
  "#7C2D12",
  "#6B2500",
];

// Status colors, anchored to the design doc's warning / error / success tokens.
const yellow: readonly [string, string, string, string, string, string, string, string, string, string] = [
  "#FFFBEB",
  "#FEF3C7",
  "#FDE68A",
  "#FCD34D",
  "#F5B342",
  "#D99327",
  "#B45309",
  "#92400E",
  "#78350F",
  "#5C2A0A",
];

const red: readonly [string, string, string, string, string, string, string, string, string, string] = [
  "#FFF1F0",
  "#FFDAD6",
  "#FFB4AB",
  "#FF8A80",
  "#F2594B",
  "#D7332A",
  "#BA1A1A",
  "#93000A",
  "#7A0007",
  "#5C0005",
];

const green: readonly [string, string, string, string, string, string, string, string, string, string] = [
  "#F0FDF4",
  "#DCFCE7",
  "#BBF7D0",
  "#86EFAC",
  "#4ADE80",
  "#22A555",
  "#15803D",
  "#166534",
  "#14532D",
  "#0D3B1F",
];

// The design doc's dark-mode surfaces, placed so Mantine's own conventions keep working:
// dark[6] is the default Card/Paper background and dark[7] the default body background.
const dark: readonly [string, string, string, string, string, string, string, string, string, string] = [
  "#F5EAE2",
  "#C7BDB5",
  "#8F847C",
  "#473E38",
  "#352E29",
  "#2B2521",
  "#221E1B",
  "#1A1715",
  "#12100E",
  "#000000",
];

export const theme = createTheme({
  fontFamily: "'Noto Sans Hebrew', system-ui, sans-serif",
  fontFamilyMonospace: "'IBM Plex Mono', monospace",
  headings: { fontFamily: "'Noto Sans Hebrew', system-ui, sans-serif" },
  primaryColor: "orange",
  primaryShade: { light: 6, dark: 3 },
  colors: { orange, yellow, red, green, dark },
  defaultRadius: "md",
  radius: { xs: "4px", sm: "8px", md: "12px", lg: "20px", xl: "24px" },
  spacing: { xs: "4px", sm: "8px", md: "16px", lg: "24px", xl: "32px" },
  // Tonal-layer surfaces from the design doc, for later use by the app shell and pages
  // that need a background a step above/below the page (not consumed yet in this PR).
  other: {
    surfaceContainerLowest: "#FFFFFF",
    surfaceContainerLow: "#FFF8F2",
    surfaceContainer: "#FDECE0",
    surfaceContainerHigh: "#F7DFCD",
    outlineVariant: "#E5D2C4",
    warningContainer: "#FEF3C7",
    onWarningContainer: "#78350F",
    successContainer: "#DCFCE7",
    onSuccessContainer: "#14532D",
    errorContainer: "#FFDAD6",
    onErrorContainer: "#93000A",
  },
  components: {
    // "No-line rule" (design doc): cards sit on a border, never a shadow, at the 20px
    // card radius rather than the 12px control radius.
    Card: Card.extend({ defaultProps: { shadow: "none", withBorder: true, radius: "lg" } }),
    Paper: Paper.extend({ defaultProps: { shadow: "none", radius: "lg" } }),
    Modal: Modal.extend({ defaultProps: { radius: "lg" } }),
    // Status pills are fully rounded regardless of the radius scale.
    Badge: Badge.extend({ defaultProps: { radius: "9999px" } }),
    // Every loading spinner is the logo with a line turning around it. Inside a button
    // there is no room for the logo, so buttons keep the plain ring.
    Loader: Loader.extend({
      defaultProps: { loaders: { ...Loader.defaultLoaders, aero: AeroLoader }, type: "aero" },
    }),
    Button: Button.extend({ defaultProps: { loaderProps: { type: "oval" } } }),
    ActionIcon: ActionIcon.extend({ defaultProps: { loaderProps: { type: "oval" } } }),
  },
});
