import { useEffect, useState, type ReactNode } from "react";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  FormControl,
  InputLabel,
  Link,
  MenuItem,
  Pagination,
  Select,
  Skeleton,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import { apiRequest } from "../../api/client";
import type { DashboardPageResponse } from "../../api/types";
import { StateBadge } from "../../components/StateBadge";
import { formatDateTime, safeExternalUrl } from "../../utils/format";

export type ResourceKey = "companies" | "careers" | "jobs" | "boards" | "queue";

interface Config {
  title: string;
  subtitle: string;
  states: string[];
  headers: string[];
  renderRow: (row: Record<string, unknown>, labels: Record<string, string>) => ReactNode[];
}

function SafeLink({ url, label }: { url: unknown; label: string }) {
  const safe = safeExternalUrl(url);
  if (!safe) return <>{label}</>;
  return (
    <Link href={safe} target="_blank" rel="noopener noreferrer" underline="hover">
      {label} ↗
    </Link>
  );
}

const RESOURCE_CONFIG: Record<ResourceKey, Config> = {
  companies: {
    title: "Catálogo empresarial",
    subtitle: "Empregadores candidatos; estar listado não implica que estejam contratando.",
    states: ["pending", "careers_found", "no_careers_seen", "unreachable"],
    headers: ["Empresa", "Setor", "Estado", "Carreiras", "Última visita"],
    renderRow: (r, labels) => [
      <Box key="name">
        <Typography variant="body2" fontWeight={650}>{String(r.name || "")}</Typography>
        <Typography variant="caption" color="text.secondary">
          <SafeLink url={r.homepage} label={String(r.domain || "")} />
        </Typography>
      </Box>,
      String(r.sector || "—"),
      <StateBadge key="st" value={String(r.state || "")} labels={labels} />,
      String(r.careers ?? 0),
      formatDateTime(r.last_checked),
    ],
  },
  careers: {
    title: "Fontes de carreira",
    subtitle: "Páginas e links de recrutamento detectados nos sites oficiais.",
    states: ["discovered", "visited"],
    headers: ["Empresa", "Fonte de carreira", "Adaptador", "Estado", "Evidência"],
    renderRow: (r, labels) => [
      String(r.company || ""),
      <SafeLink key="u" url={r.url} label="Abrir página" />,
      String(r.adapter || ""),
      <StateBadge key="st" value={String(r.state || "")} labels={labels} />,
      <SafeLink key="ev" url={r.evidence_url} label="Origem" />,
    ],
  },
  jobs: {
    title: "Vagas observadas (legado / JSON-LD)",
    subtitle: "Histórico de vagas nativas e Greenhouse legado.",
    states: ["confirmed", "uncertain", "closed", "not_listed"],
    headers: ["Empresa / Cargo", "Local", "Estado registrado", "Verificação", "Fonte"],
    renderRow: (r, labels) => [
      <Box key="t">
        <Typography variant="body2" fontWeight={650}>{String(r.company || "")}</Typography>
        <Typography variant="caption"><SafeLink url={r.url} label={String(r.title || "")} /></Typography>
      </Box>,
      String(r.location || "—"),
      <Box key="st">
        <StateBadge value={String(r.state || "")} labels={labels} />
        <Typography variant="caption" color="text.secondary" display="block">{String(r.evidence || "")}</Typography>
      </Box>,
      formatDateTime(r.checked),
      String(r.origin || ""),
    ],
  },
  boards: {
    title: "Boards de ATS",
    subtitle: "Fontes públicas de vagas relidas periodicamente (a cada 6 horas).",
    states: ["new", "active", "empty", "error", "gone"],
    headers: ["Empresa / Board", "ATS", "Estado", "Abertas", "Última leitura", "Origem / Erro"],
    renderRow: (r, labels) => [
      <Box key="b">
        <Typography variant="body2" fontWeight={650}>{String(r.company || "")}</Typography>
        <Typography variant="caption" color="text.secondary">{String(r.board || "")}</Typography>
      </Box>,
      String(r.ats || ""),
      <StateBadge key="st" value={String(r.state || "")} labels={labels} />,
      String(r.open_count ?? 0),
      formatDateTime(r.last_ok),
      <Box key="src">
        <Typography variant="body2">{String(r.source || "")}</Typography>
        {Boolean(r.last_error) && (
          <Typography variant="caption" color="error.main" display="block">{String(r.last_error)}</Typography>
        )}
      </Box>,
    ],
  },
  queue: {
    title: "Fila de descoberta",
    subtitle: "Agendamento persistente com lease recuperável e retry exponencial.",
    states: ["pending", "running", "retry", "disabled"],
    headers: ["Fonte / Tarefa", "Estado", "Tentativas", "Próxima execução", "Último erro"],
    renderRow: (r, labels) => [
      <Box key="q">
        <Typography variant="body2" fontWeight={650}>{String(r.source || "")}</Typography>
        <Typography variant="caption"><SafeLink url={r.url} label={String(r.kind || "")} /></Typography>
      </Box>,
      <StateBadge key="st" value={String(r.state || "")} labels={labels} />,
      String(r.attempts ?? 0),
      r.next_due ? formatDateTime(r.next_due) : "Agora",
      String(r.last_error || "—"),
    ],
  },
};

export function ResourceTable({
  resource,
  labels,
  refreshTick,
}: {
  resource: ResourceKey;
  labels: Record<string, string>;
  refreshTick: number;
}) {
  const cfg = RESOURCE_CONFIG[resource];
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [stateFilter, setStateFilter] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<DashboardPageResponse | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setSearch("");
    setDebouncedSearch("");
    setStateFilter("");
    setPage(1);
  }, [resource]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search.trim());
      setPage(1);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    const qs = new URLSearchParams({ page: String(page) });
    if (debouncedSearch) qs.set("q", debouncedSearch);
    if (stateFilter) qs.set("state", stateFilter);
    setError("");
    apiRequest<DashboardPageResponse>(`/api/v1/dashboard/${resource}?${qs.toString()}`)
      .then(setData)
      .catch(() => setError("Não foi possível consultar este recurso."));
  }, [resource, debouncedSearch, stateFilter, page, refreshTick]);

  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <Card>
      <CardContent sx={{ p: 2.5 }}>
        <Typography variant="h6">{cfg.title}</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          {cfg.subtitle}
        </Typography>

        <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} sx={{ mb: 2 }}>
          <TextField
            size="small"
            placeholder="Pesquisar..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            sx={{ flexGrow: 1, maxWidth: { sm: 340 } }}
          />
          <FormControl size="small" sx={{ minWidth: 190 }}>
            <InputLabel>Estado</InputLabel>
            <Select
              label="Estado"
              value={stateFilter}
              onChange={(e) => {
                setStateFilter(e.target.value);
                setPage(1);
              }}
            >
              <MenuItem value="">Todos os estados</MenuItem>
              {cfg.states.map((st) => (
                <MenuItem key={st} value={st}>
                  {labels[st] || st}
                </MenuItem>
              ))}
            </Select>
          </FormControl>
          {(search || stateFilter) && (
            <Button
              variant="outlined"
              size="small"
              onClick={() => {
                setSearch("");
                setStateFilter("");
                setPage(1);
              }}
            >
              Limpar
            </Button>
          )}
        </Stack>

        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}

        {!data ? (
          <Skeleton variant="rounded" height={240} />
        ) : data.items.length === 0 ? (
          <Typography variant="body2" color="text.secondary" sx={{ py: 4, textAlign: "center" }}>
            Nenhum registro nesta seleção.
          </Typography>
        ) : (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  {cfg.headers.map((h) => (
                    <TableCell key={h}>{h}</TableCell>
                  ))}
                </TableRow>
              </TableHead>
              <TableBody>
                {data.items.map((row, idx) => (
                  <TableRow key={idx} hover>
                    {cfg.renderRow(row, labels).map((cell, ci) => (
                      <TableCell key={ci}>{cell}</TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        )}

        {data && (
          <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" alignItems="center" spacing={1.5} sx={{ mt: 2 }}>
            <Typography variant="caption" color="text.secondary">
              {data.total} registro{data.total !== 1 ? "s" : ""} · página {data.page} de {totalPages}
            </Typography>
            {totalPages > 1 && (
              <Pagination count={totalPages} page={page} color="primary" size="small" onChange={(_, p) => setPage(p)} />
            )}
          </Stack>
        )}
      </CardContent>
    </Card>
  );
}
