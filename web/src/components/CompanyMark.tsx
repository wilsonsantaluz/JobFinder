import { Box } from "@mui/material";
import { useTheme } from "@mui/material/styles";
import { companyInitials } from "../utils/format";

const LIGHT_COLORS = [
  { bg: "#edf0ff", fg: "#4348c2" },
  { bg: "#e3f5ef", fg: "#0b6e55" },
  { bg: "#fef1e6", fg: "#9a4d12" },
  { bg: "#f3ecff", fg: "#6338ad" },
  { bg: "#e6f3fb", fg: "#175e8c" },
];

const DARK_COLORS = [
  { bg: "#252e50", fg: "#a8b2ff" },
  { bg: "#173c33", fg: "#76e5bc" },
  { bg: "#3f2b18", fg: "#f6c38b" },
  { bg: "#32244a", fg: "#cfaeff" },
  { bg: "#183347", fg: "#82cbff" },
];

export function CompanyMark({ name, size = 44 }: { name: string; size?: number }) {
  const theme = useTheme();
  const palette = theme.palette.mode === "dark" ? DARK_COLORS : LIGHT_COLORS;
  const hash = Array.from(name).reduce((sum, ch) => sum + ch.charCodeAt(0), 0);
  const pair = palette[hash % palette.length];
  return (
    <Box
      aria-hidden="true"
      sx={{
        width: size,
        height: size,
        borderRadius: 2.5,
        display: "grid",
        placeItems: "center",
        flexShrink: 0,
        fontWeight: 800,
        fontSize: Math.round(size * 0.34),
        letterSpacing: "-0.02em",
        bgcolor: pair.bg,
        color: pair.fg,
      }}
    >
      {companyInitials(name)}
    </Box>
  );
}
