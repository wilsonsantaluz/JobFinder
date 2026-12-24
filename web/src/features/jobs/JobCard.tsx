import { Box, Card, CardActionArea, Chip, Stack, Typography } from "@mui/material";
import { alpha } from "@mui/material/styles";
import ChatBubbleOutlineIcon from "@mui/icons-material/ChatBubbleOutline";
import CheckCircleOutlineIcon from "@mui/icons-material/CheckCircleOutline";
import type { FacetsResponse, JobItem } from "../../api/types";
import { CompanyMark } from "../../components/CompanyMark";
import { ago, formatDay, formatPlace } from "../../utils/format";

interface Props {
  job: JobItem;
  facets: FacetsResponse | null;
  selected?: boolean;
  onSelect: () => void;
}

export function JobCard({ job, facets, selected = false, onSelect }: Props) {
  const modeLabel = facets?.labels.modo[job.remote] || job.remote;
  const levelLabel = facets?.labels.nivel[job.seniority] || job.seniority;
  const familyLabel = facets?.labels.familia[job.family] || job.family;
  const when = job.posted_at ? `Publicada ${formatDay(job.posted_at)}` : `Vista ${ago(job.first_seen)}`;

  return (
    <Card
      sx={(theme) => ({
        borderColor: selected ? theme.palette.primary.main : theme.palette.divider,
        bgcolor: selected ? alpha(theme.palette.primary.main, theme.palette.mode === "dark" ? 0.1 : 0.04) : theme.palette.background.paper,
        "&:hover": {
          borderColor: alpha(theme.palette.primary.main, 0.7),
        },
      })}
    >
      <CardActionArea onClick={onSelect} sx={{ p: { xs: 2, sm: 2.25 } }}>
        <Stack direction="row" spacing={1.75} alignItems="flex-start">
          <CompanyMark name={job.company} size={44} />
          <Box sx={{ flexGrow: 1, minWidth: 0 }}>
            <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
              <Typography variant="subtitle1" fontWeight={700} sx={{ lineHeight: 1.25 }}>
                {job.title}
              </Typography>
              {job.is_new && <Chip size="small" color="success" label="Nova" sx={{ height: 22, fontSize: "0.7rem" }} />}
              {job.seen && <Chip size="small" variant="outlined" label="Você já viu" sx={{ height: 22, fontSize: "0.7rem" }} />}
              {job.comments_count > 0 && (
                <Chip
                  size="small"
                  variant="outlined"
                  icon={<ChatBubbleOutlineIcon sx={{ fontSize: 13 }} />}
                  label={job.comments_count}
                  sx={{ height: 22, fontSize: "0.7rem" }}
                />
              )}
            </Stack>

            <Typography variant="body2" color="text.secondary" sx={{ mt: 0.4 }}>
              <Box component="span" sx={{ fontWeight: 600, color: "text.primary" }}>
                {job.company}
              </Box>
              {" · "}
              {formatPlace(job)}
            </Typography>

            <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap sx={{ mt: 1.25 }}>
              {job.remote && (
                <Chip
                  size="small"
                  label={modeLabel}
                  color={job.remote === "remote" ? "success" : "default"}
                  variant={job.remote === "remote" ? "filled" : "outlined"}
                  sx={{ height: 24, fontSize: "0.74rem" }}
                />
              )}
              {job.seniority && <Chip size="small" label={levelLabel} variant="outlined" sx={{ height: 24, fontSize: "0.74rem" }} />}
              {job.family && <Chip size="small" label={familyLabel} sx={{ height: 24, fontSize: "0.74rem" }} />}
              {job.tags.slice(0, 3).map((tag) => (
                <Chip key={tag} size="small" label={tag} variant="outlined" sx={{ height: 24, fontSize: "0.72rem", opacity: 0.85 }} />
              ))}
            </Stack>

            <Stack direction="row" spacing={2} alignItems="center" flexWrap="wrap" sx={{ mt: 1.25 }}>
              <Typography variant="caption" color="text.secondary">
                {when}
              </Typography>
              <Stack direction="row" spacing={0.5} alignItems="center">
                <CheckCircleOutlineIcon color="success" sx={{ fontSize: 14 }} />
                <Typography variant="caption" color="success.main" fontWeight={600}>
                  Verificada {ago(job.last_seen)}
                </Typography>
              </Stack>
            </Stack>
          </Box>
        </Stack>
      </CardActionArea>
    </Card>
  );
}
