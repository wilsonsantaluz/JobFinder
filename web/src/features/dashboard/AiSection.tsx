import { useEffect, useState } from "react";
import {
  Alert,
  Box,
  Card,
  CardContent,
  LinearProgress,
  Skeleton,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from "@mui/material";
import { apiRequest } from "../../api/client";
import type { DashboardAiResponse } from "../../api/types";
import { formatDateTime } from "../../utils/format";

const nf = new Intl.NumberFormat("pt-BR");

function Kpi({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Card sx={{ flex: "1 1 180px" }}>
      <CardContent sx={{ p: 2.5 }}>
        <Typography variant="caption" color="text.secondary">
          {label}
        </Typography>
        <Typography variant="h5" fontWeight={800}>
          {value}
        </Typography>
        {hint && (
          <Typography variant="caption" color="text.secondary">
            {hint}
          </Typography>
        )}
      </CardContent>
    </Card>
  );
}

function SimpleTable({ title, head, rows }: { title: string; head: string[]; rows: (string | number)[][] }) {
  return (
    <Card>
      <CardContent sx={{ p: 2.5 }}>
        <Typography variant="subtitle1" fontWeight={700} gutterBottom>
          {title}
        </Typography>
        {rows.length === 0 ? (
          <Typography variant="body2" color="text.secondary">
            Sem registros.
          </Typography>
        ) : (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  {head.map((h, i) => (
                    <TableCell key={h} align={i === 0 ? "left" : "right"}>
                      {h}
                    </TableCell>
                  ))}
                </TableRow>
              </TableHead>
              <TableBody>
                {rows.map((row, r) => (
                  <TableRow key={r}>
                    {row.map((cell, i) => (
                      <TableCell key={i} align={i === 0 ? "left" : "right"}>
                        {typeof cell === "number" ? nf.format(cell) : cell}
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </CardContent>
    </Card>
  );
}

export function AiSection({ refreshTick }: { refreshTick: number }) {
  const [data, setData] = useState<DashboardAiResponse | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    apiRequest<DashboardAiResponse>("/api/v1/dashboard/ai")
      .then((d) => alive && (setData(d), setError("")))
      .catch((e: unknown) => alive && setError(e instanceof Error ? e.message : "Falha ao carregar."));
    return () => {
      alive = false;
    };
  }, [refreshTick]);

  if (error) return <Alert severity="error">{error}</Alert>;
  if (!data) return <Skeleton variant="rounded" height={320} />;
  const { ai, render, growth } = data;

  return (
    <Stack spacing={2.5}>
      <Card>
        <CardContent sx={{ p: 2.5 }}>
          <Typography variant="subtitle1" fontWeight={700}>
            Chamadas de IA hoje (dia UTC {ai.day})
          </Typography>
          <Typography variant="h4" fontWeight={800}>
            {nf.format(ai.calls)}
            {ai.budget !== null && (
              <Box component="span" sx={{ color: "text.secondary", fontWeight: 500 }}>
                {" "}
                / {nf.format(ai.budget)}
              </Box>
            )}
          </Typography>
          {ai.percent !== null && (
            <LinearProgress
              variant="determinate"
              value={Math.min(100, ai.percent)}
              color={ai.percent >= 90 ? "error" : ai.percent >= 70 ? "warning" : "primary"}
              sx={{ height: 8, borderRadius: 4, my: 1 }}
            />
          )}
          <Typography variant="body2" color="text.secondary">
            {ai.budget === null
              ? "Teto diário ainda não registrado: aparece após a primeira execução do job noturno."
              : `${nf.format(ai.remaining ?? 0)} chamadas restantes (${ai.percent}% do teto). Respostas em cache (${nf.format(ai.cache_entries)}) não contam.`}
          </Typography>
        </CardContent>
      </Card>

      <Stack direction="row" gap={2} flexWrap="wrap">
        <Kpi label="Erros hoje" value={nf.format(ai.errors)} />
        <Kpi label="Tokens de entrada hoje" value={nf.format(ai.tokens_in)} />
        <Kpi label="Tokens de saída hoje" value={nf.format(ai.tokens_out)} />
        <Kpi
          label="Empresas renderizadas"
          value={`${nf.format(render.rendered)} / ${nf.format(render.companies)}`}
          hint={render.last_rendered_at ? `última: ${formatDateTime(new Date(render.last_rendered_at * 1000).toISOString())}` : "nenhuma ainda"}
        />
        <Kpi label="Com vagas (IA ou JSON-LD)" value={nf.format(render.with_jobs)} hint={`${nf.format(render.open_rendered)} abertas agora`} />
        <Kpi label="Com ATS novo por link" value={nf.format(render.with_new_ats)} hint={`${nf.format(render.errors)} com erro`} />
      </Stack>

      <SimpleTable
        title="IA por provedor (hoje)"
        head={["Provedor", "Chamadas", "Erros", "Tokens entrada", "Tokens saída"]}
        rows={ai.by_provider.map((p) => [p.provider, p.calls, p.errors, p.tokens_in, p.tokens_out])}
      />
      <SimpleTable
        title="IA nos últimos 7 dias"
        head={["Dia (UTC)", "Chamadas", "Erros", "Tokens entrada", "Tokens saída"]}
        rows={ai.days.map((d) => [d.day, d.calls, d.errors, d.tokens_in, d.tokens_out])}
      />
      <SimpleTable
        title="Job noturno: como cada empresa foi resolvida"
        head={["Via", "Empresas"]}
        rows={render.by_via.map((v) => [v.via, v.n])}
      />
      <SimpleTable
        title="Vagas abertas por ATS (total / Brasil)"
        head={["ATS", "Total", "Brasil"]}
        rows={growth.open_by_ats.map((r) => [r.ats, r.total, r.br ?? 0])}
      />
      <SimpleTable
        title="Vagas novas nas últimas 24h, sem contar a primeira leitura de cada board (total / Brasil)"
        head={["ATS", "Total", "Brasil"]}
        rows={growth.new_postings_24h.map((r) => [r.ats, r.total, r.br ?? 0])}
      />
      <SimpleTable
        title="Boards novos nas últimas 24h, por origem"
        head={["ATS", "Origem", "Boards"]}
        rows={growth.new_boards_24h.map((r) => [r.ats, r.source, r.n])}
      />
      <SimpleTable
        title="Maiores boards novos (explicam saltos no total)"
        head={["Empresa", "ATS", "Origem", "Vagas abertas", "No Brasil"]}
        rows={growth.top_new_boards_24h.map((r) => [r.company || r.board, r.ats, r.source, r.open_total ?? 0, r.open_br])}
      />
    </Stack>
  );
}
