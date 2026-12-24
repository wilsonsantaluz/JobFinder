import { Chip } from "@mui/material";

const GOOD = new Set(["confirmed", "careers_found", "site_found", "ok", "active", "open"]);
const WARN = new Set(["retry", "uncertain", "needs_review", "pending"]);
const BAD = new Set(["error", "closed", "unreachable", "not_listed", "gone"]);

export function StateBadge({ value, labels }: { value: string; labels?: Record<string, string> }) {
  const color = GOOD.has(value) ? "success" : WARN.has(value) ? "warning" : BAD.has(value) ? "error" : "default";
  return <Chip size="small" variant="outlined" color={color} label={labels?.[value] || value} sx={{ fontWeight: 650 }} />;
}
