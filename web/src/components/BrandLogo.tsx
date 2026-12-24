import { Box, Typography } from "@mui/material";

export function BrandLogo({ size = 34, compact = false }: { size?: number; compact?: boolean }) {
  return (
    <Box sx={{ display: "inline-flex", alignItems: "center", gap: 1.25, textDecoration: "none", color: "text.primary" }}>
      <Box component="img" src="/brand.svg" alt="" width={size} height={size} sx={{ display: "block", flexShrink: 0 }} />
      {!compact && (
        <Typography
          component="span"
          sx={{
            fontWeight: 800,
            fontSize: size >= 34 ? "1.3rem" : "1.1rem",
            letterSpacing: "-0.045em",
            lineHeight: 1,
          }}
        >
          JobFinder
          <Box component="span" sx={{ color: "primary.main" }}>
            .
          </Box>
        </Typography>
      )}
    </Box>
  );
}
