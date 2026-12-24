import { createTheme, alpha, type PaletteMode } from "@mui/material/styles";

const TOKENS = {
  light: {
    bg: "#f5f6fa",
    surface: "#ffffff",
    surfaceAlt: "#f0f2f8",
    text: "#172039",
    muted: "#566581",
    line: "#dfe4ed",
    brand: "#4d52d1",
    brandSoft: "#edf0ff",
    brandInk: "#ffffff",
    good: "#08765b",
    goodBg: "#e0f6ed",
    warn: "#944b14",
    warnBg: "#fef2e6",
    danger: "#ad263b",
    dangerBg: "#fcebef",
    chip: "#eef1f6",
  },
  dark: {
    bg: "#101522",
    surface: "#181f30",
    surfaceAlt: "#1e273c",
    text: "#f1f4ff",
    muted: "#aab6ce",
    line: "#303b52",
    brand: "#9ca7ff",
    brandSoft: "#252e50",
    brandInk: "#101522",
    good: "#76e5bc",
    goodBg: "#153d34",
    warn: "#f6c38b",
    warnBg: "#422d1a",
    danger: "#ffb1bf",
    dangerBg: "#482737",
    chip: "#242d40",
  },
} as const;

export function getPaletteTokens(mode: PaletteMode) {
  return TOKENS[mode];
}

export function createJobFinderTheme(mode: PaletteMode) {
  const t = TOKENS[mode];
  return createTheme({
    palette: {
      mode,
      primary: {
        main: t.brand,
        contrastText: t.brandInk,
      },
      success: { main: t.good },
      warning: { main: t.warn },
      error: { main: t.danger },
      background: {
        default: t.bg,
        paper: t.surface,
      },
      text: {
        primary: t.text,
        secondary: t.muted,
      },
      divider: t.line,
    },
    shape: {
      borderRadius: 10,
    },
    typography: {
      fontFamily: '"Inter", "Plus Jakarta Sans", system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
      h1: { fontWeight: 800, letterSpacing: "-0.035em", lineHeight: 1.15 },
      h2: { fontWeight: 750, letterSpacing: "-0.03em", lineHeight: 1.2 },
      h3: { fontWeight: 700, letterSpacing: "-0.025em", lineHeight: 1.25 },
      h4: { fontWeight: 700, letterSpacing: "-0.02em" },
      h5: { fontWeight: 700, letterSpacing: "-0.02em" },
      h6: { fontWeight: 700, letterSpacing: "-0.015em" },
      button: { textTransform: "none", fontWeight: 650 },
    },
    components: {
      MuiCssBaseline: {
        styleOverrides: {
          body: {
            backgroundColor: t.bg,
            color: t.text,
            WebkitFontSmoothing: "antialiased",
          },
          "a": {
            color: t.brand,
          },
        },
      },
      MuiPaper: {
        defaultProps: { elevation: 0 },
        styleOverrides: {
          root: {
            backgroundImage: "none",
            borderColor: t.line,
          },
        },
      },
      MuiCard: {
        defaultProps: { elevation: 0 },
        styleOverrides: {
          root: {
            borderRadius: 12,
            border: `1px solid ${t.line}`,
            transition: "border-color 0.2s ease, box-shadow 0.2s ease, background-color 0.2s ease",
          },
        },
      },
      MuiButton: {
        defaultProps: { disableElevation: true },
        styleOverrides: {
          root: {
            borderRadius: 10,
            paddingLeft: 16,
            paddingRight: 16,
            minHeight: 40,
            transition: "all 0.2s ease-in-out",
          },
          outlined: {
            borderColor: t.line,
            color: t.text,
            "&:hover": {
              borderColor: t.brand,
              backgroundColor: alpha(t.brand, 0.06),
            },
          },
        },
      },
      MuiOutlinedInput: {
        styleOverrides: {
          root: {
            borderRadius: 10,
            backgroundColor: t.surface,
            "& .MuiOutlinedInput-notchedOutline": {
              borderColor: t.line,
            },
            "&:hover .MuiOutlinedInput-notchedOutline": {
              borderColor: alpha(t.brand, 0.6),
            },
          },
        },
      },
      MuiChip: {
        styleOverrides: {
          root: {
            fontWeight: 600,
            borderRadius: 8,
          },
        },
      },
      MuiAppBar: {
        defaultProps: { elevation: 0 },
        styleOverrides: {
          root: {
            backgroundColor: alpha(t.surface, 0.88),
            backdropFilter: "blur(12px)",
            borderBottom: `1px solid ${t.line}`,
            color: t.text,
          },
        },
      },
      MuiDialog: {
        styleOverrides: {
          paper: {
            borderRadius: 14,
            border: `1px solid ${t.line}`,
          },
        },
      },
      MuiTableCell: {
        styleOverrides: {
          head: {
            fontWeight: 700,
            fontSize: "0.75rem",
            textTransform: "uppercase",
            letterSpacing: "0.04em",
            color: t.muted,
            backgroundColor: t.surfaceAlt,
          },
        },
      },
    },
  });
}
