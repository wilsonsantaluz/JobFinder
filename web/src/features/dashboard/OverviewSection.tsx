import {
  Box,
  Card,
  CardContent,
  LinearProgress,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from "@mui/material";
import type { DashboardOverviewResponse } from "../../api/types";
import { StateBadge } from "../../components/StateBadge";
import { formatDateTime } from "../../utils/format";

function DistributionCard({
  title,
  data,
  labels,
}: {
  title: string;
  data: Record<string, number>;
  labels: Record<string, string>;
}) {
  const entries = Object.entries(data).sort((a, b) => a[0].localeCompare(b[0]));
  const total = entries.reduce((sum, [, n]) => sum + n, 0);

  return (
    <Card>
      <CardContent sx={{ p: 2.5 }}>
        <Typography variant="subtitle1" fontWeight={700} gutterBottom>
          {title}
        </Typography>
        {total === 0 ? (
          <Typography variant="body2" color="text.secondary">
            Sem registros.
          </Typography>
        ) : (
          <Stack spacing={1.5} sx={{ mt: 1.5 }}>
            {entries.map(([state, n]) => {
              const pct = Math.round((n / total) * 100);
              return (
                <Box key={state}>
                  <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 0.5 }}>
                    <StateBadge value={state} labels={labels} />
                    <Typography variant="body2" fontWeight={700}>
                      {n} <Box component="span" sx={{ color: "text.secondary", fontWeight: 500 }}>({pct}%)</Box>
                    </Typography>
                  </Stack>
                  <LinearProgress
                    variant="determinate"
                    value={(n / total) * 100}
                    sx={{ height: 7, borderRadius: 4, bgcolor: "action.hover" }}
                  />
                </Box>
              );
            })}
          </Stack>
        )}
      </CardContent>
    </Card>
  );
}

export function OverviewSection({ data }: { data: DashboardOverviewResponse }) {
  const m = data.metrics;
  const kpis = [
    { label: "Empresas no catálogo", value: m.companies, hint: "Domínios identificados" },
    { label: "Empresas visitadas", value: m.visited, hint: "Histórico de exploração" },
    { label: "Fontes de carreira", value: m.career_sources, hint: "Links institucionais" },
    { label: "Vagas abertas (ATS)", value: m.postings.open || 0, hint: "Lidas da listagem oficial" },
    {
      label: "Boards de ATS",
      value: Object.values(m.ats_boards).reduce((s, n) => s + n, 0),
      hint: "Fontes monitoradas",
    },
  ];

  return (
    <Stack spacing={3}>
      <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr 1fr", md: "repeat(5, 1fr)" }, gap: 2 }}>
        {kpis.map((k) => (
          <Card key={k.label}>
            <CardContent sx={{ p: 2.25 }}>
              <Typography variant="caption" color="text.secondary" fontWeight={600}>
                {k.label}
              </Typography>
              <Typography variant="h4" sx={{ my: 0.5 }}>
                {k.value}
              </Typography>
              <Typography variant="caption" color="text.secondary">
                {k.hint}
              </Typography>
            </CardContent>
          </Card>
        ))}
      </Box>

      <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", md: "repeat(2, 1fr)", lg: "repeat(3, 1fr)" }, gap: 2 }}>
        <DistributionCard title="Cobertura de empresas" data={m.company_states} labels={data.labels} />
        <DistributionCard title="Fila de descoberta" data={m.queue} labels={data.labels} />
        <DistributionCard title="Perfis empresariais" data={m.leads} labels={data.labels} />
        <DistributionCard title="Boards de ATS" data={m.ats_boards} labels={data.labels} />
        <DistributionCard title="Vagas (ATS)" data={m.postings} labels={data.labels} />
      </Box>

      <Card>
        <CardContent sx={{ p: 2.5 }}>
          <Typography variant="h6" gutterBottom>
            Rodadas recentes
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            Execuções registradas pelo serviço contínuo de catálogo.
          </Typography>
          {data.cycles.length === 0 ? (
            <Typography variant="body2" color="text.secondary">
              Nenhum ciclo registrado ainda.
            </Typography>
          ) : (
            <TableContainer>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Início</TableCell>
                    <TableCell>Fim</TableCell>
                    <TableCell align="right">Tarefas</TableCell>
                    <TableCell align="right">Novas empresas</TableCell>
                    <TableCell align="right">Visitadas</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {data.cycles.map((c) => (
                    <TableRow key={c.id} hover>
                      <TableCell>{formatDateTime(c.started_at)}</TableCell>
                      <TableCell>{formatDateTime(c.finished_at)}</TableCell>
                      <TableCell align="right">{c.tasks_processed}</TableCell>
                      <TableCell align="right">{c.new_companies}</TableCell>
                      <TableCell align="right">{c.visited}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </CardContent>
      </Card>
    </Stack>
  );
}
