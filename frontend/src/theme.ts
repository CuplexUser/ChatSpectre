import { createTheme, type PaletteMode } from "@mui/material/styles";

// Chart colors come from the validated reference palette (categorical slots 1-2, sequential blue ramp).
export const vizColors = {
  light: {
    surface: "#ffffff",
    plane: "#f9f9f9",
    ink: "#191919",
    ink2: "#666666",
    grid: "#e7e7e7",
    baseline: "#c2c2c2",
    series1: "#257de0", // all messages / joins
    series2: "#f47230", // flagged accounts / leaves
    seq: ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"],
  },
  dark: {
    surface: "#191919",
    plane: "#0b0b0b",
    ink: "#efefef",
    ink2: "#9c9c9c",
    grid: "#303030",
    baseline: "#474747",
    series1: "#338ced",
    series2: "#e76624",
    seq: ["#0e3d7e", "#1757ac", "#2370cd", "#338ced", "#6aabf1", "#9dc8f7", "#cce3fd"],
  },
} as const;

export function buildTheme(mode: PaletteMode) {
  const v = vizColors[mode];
  return createTheme({
    palette: {
      mode,
      primary: { main: v.series1 },
      secondary: { main: v.series2 },
      background: { default: v.plane, paper: v.surface },
      text: { primary: v.ink, secondary: v.ink2 },
      divider: mode === "dark" ? "rgba(255,255,255,0.10)" : "rgba(11,11,11,0.10)",
    },
    shape: { borderRadius: 8 },
    typography: {
      fontFamily: '"Inter", system-ui, -apple-system, "Segoe UI", sans-serif',
      h4: { fontWeight: 650, letterSpacing: "-0.02em" },
      h5: { fontWeight: 650, letterSpacing: "-0.01em" },
      h6: { fontWeight: 600, fontSize: "1rem" },
      overline: { letterSpacing: "0.08em", fontWeight: 600 },
    },
    components: {
      MuiPaper: {
        defaultProps: { elevation: 0 },
        styleOverrides: { root: { backgroundImage: "none" } },
      },
      MuiCard: {
        defaultProps: { variant: "outlined" },
      },
      MuiButton: {
        defaultProps: { disableElevation: true },
        styleOverrides: { root: { textTransform: "none", fontWeight: 600 } },
      },
      MuiChip: {
        styleOverrides: { root: { fontWeight: 500 } },
      },
    },
  });
}
