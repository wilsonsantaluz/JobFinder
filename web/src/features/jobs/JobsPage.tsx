import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  Drawer,
  FormControl,
  InputAdornment,
  InputLabel,
  MenuItem,
  Pagination,
  Select,
  Skeleton,
  Stack,
  TextField,
  Typography,
  useMediaQuery,
} from "@mui/material";
import { useTheme } from "@mui/material/styles";
import CheckCircleOutlineIcon from "@mui/icons-material/CheckCircleOutline";
import FilterListIcon from "@mui/icons-material/FilterList";
import SearchIcon from "@mui/icons-material/Search";
import { apiRequest } from "../../api/client";
import type { FacetsResponse, JobListResponse } from "../../api/types";
import { ago } from "../../utils/format";
import { FilterControls, type JobFilterValues } from "./FilterControls";
import { JobCard } from "./JobCard";
import { JobDetailPanel } from "./JobDetailPanel";

function readFilters(params: URLSearchParams): JobFilterValues {
  return {
    q: params.get("q") || "",
    familia: params.get("familia") || "",
    nivel: params.get("nivel") || "",
    modo: params.get("modo") || "",
    pais: params.get("pais") || "",
    uf: (params.get("uf") || "").toUpperCase(),
    cidade: params.get("cidade") || "",
    empresa: params.get("empresa") || "",
    periodo: params.get("periodo") || "",
    ordem: params.get("ordem") === "empresa" ? "empresa" : "recentes",
  };
}

export function JobsPage() {
  const theme = useTheme();
  const isWide = useMediaQuery(theme.breakpoints.up("lg"));
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const values = useMemo(() => readFilters(params), [params]);
  const page = Math.max(1, Number(params.get("page") || "1") || 1);

  const [searchInput, setSearchInput] = useState(values.q);
  const [facets, setFacets] = useState<FacetsResponse | null>(null);
  const [jobsData, setJobsData] = useState<JobListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);

  useEffect(() => {
    setSearchInput(values.q);
  }, [values.q]);

  const updateParams = useCallback(
    (patch: Partial<JobFilterValues> & { page?: number }) => {
      const next = new URLSearchParams(params);
      for (const [k, v] of Object.entries(patch)) {
        if (v === undefined || v === "" || (k === "ordem" && v === "recentes") || (k === "page" && v === 1)) {
          next.delete(k);
        } else {
          next.set(k, String(v));
        }
      }
      if (!("page" in patch)) {
        next.delete("page");
      }
      setParams(next, { replace: false });
    },
    [params, setParams],
  );

  // Debounce da busca textual
  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (searchInput.trim() !== values.q) {
        updateParams({ q: searchInput.trim() });
      }
    }, 300);
    return () => window.clearTimeout(timer);
  }, [searchInput, values.q, updateParams]);

  // Facetas reativas por UF
  useEffect(() => {
    const qs = values.uf ? `?uf=${encodeURIComponent(values.uf)}` : "";
    apiRequest<FacetsResponse>(`/api/v1/facets${qs}`)
      .then(setFacets)
      .catch(() => {});
  }, [values.uf]);

  const fetchJobs = useCallback(async () => {
    setLoading(true);
    setError("");
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(values)) {
      if (v) qs.set(k, v);
    }
    qs.set("page", String(page));
    try {
      const data = await apiRequest<JobListResponse>(`/api/v1/jobs?${qs.toString()}`);
      setJobsData(data);
      setSelectedId((prev) => {
        if (data.items.length === 0) return null;
        if (prev && data.items.some((j) => j.id === prev)) return prev;
        return data.items[0].id;
      });
    } catch {
      setError("Não foi possível carregar as vagas agora. Tente novamente em instantes.");
    } finally {
      setLoading(false);
    }
  }, [values, page]);

  useEffect(() => {
    void fetchJobs();
  }, [fetchJobs]);

  const resetFilters = () => {
    setSearchInput("");
    setParams(new URLSearchParams());
  };

  const activeChips: { key: keyof JobFilterValues; label: string }[] = [];
  if (values.familia) activeChips.push({ key: "familia", label: facets?.labels.familia[values.familia] || values.familia });
  if (values.nivel) activeChips.push({ key: "nivel", label: facets?.labels.nivel[values.nivel] || values.nivel });
  if (values.modo) activeChips.push({ key: "modo", label: facets?.labels.modo[values.modo] || values.modo });
  if (values.pais) {
    const pMap: Record<string, string> = { br: "Brasil", exterior: "Exterior", global: "Remoto global", br_global: "Brasil + remoto global" };
    activeChips.push({ key: "pais", label: pMap[values.pais] || values.pais });
  }
  if (values.uf) activeChips.push({ key: "uf", label: values.uf });
  if (values.cidade) {
    const cityName = facets?.cidades.find((c) => c.key === values.cidade)?.name || values.cidade;
    activeChips.push({ key: "cidade", label: cityName });
  }
  if (values.empresa) activeChips.push({ key: "empresa", label: values.empresa });
  if (values.periodo) {
    const dMap: Record<string, string> = { "1": "24 horas", "7": "7 dias", "30": "30 dias" };
    activeChips.push({ key: "periodo", label: dMap[values.periodo] || values.periodo });
  }

  const totalPages = jobsData ? Math.max(1, Math.ceil(jobsData.total / jobsData.page_size)) : 1;

  return (
    <Stack spacing={2.5}>
      <Card
        sx={(t) => ({
          background:
            t.palette.mode === "dark"
              ? "linear-gradient(135deg, #1d2642 0%, #141b2d 100%)"
              : "linear-gradient(135deg, #edf0ff 0%, #f8f9fd 100%)",
        })}
      >
        <CardContent sx={{ p: { xs: 2, md: 3 } }}>
          <Stack
            direction={{ xs: "column", md: "row" }}
            justifyContent="space-between"
            alignItems={{ md: "center" }}
            spacing={1.5}
            sx={{ mb: 2 }}
          >
            <Box>
              <Typography variant="h4" sx={{ fontSize: { xs: "1.45rem", md: "1.9rem" } }}>
                Vagas de tecnologia,{" "}
                <Box component="span" sx={{ color: "primary.main" }}>
                  direto da fonte.
                </Box>
              </Typography>
              <Typography variant="body2" color="text.secondary" sx={{ mt: 0.4 }}>
                Acompanhamos páginas de carreira e ATS oficiais com evidência de verificação.
              </Typography>
            </Box>
            {facets && (
              <Stack direction="row" spacing={1.5} flexWrap="wrap" useFlexGap alignItems="center">
                <Chip label={`${facets.total} vagas abertas`} color="primary" variant="outlined" />
                <Chip label={`${facets.companies} empresas`} variant="outlined" />
                <Chip label={`${facets.new_24h} novas (24h)`} color="success" variant="outlined" />
                <Stack direction="row" spacing={0.5} alignItems="center">
                  <CheckCircleOutlineIcon color="success" sx={{ fontSize: 16 }} />
                  <Typography variant="caption" color="text.secondary">
                    Verificadas {ago(facets.last_checked)}
                  </Typography>
                </Stack>
              </Stack>
            )}
          </Stack>

          <Stack direction={{ xs: "column", sm: "row" }} spacing={1.25}>
            <TextField
              fullWidth
              placeholder="Cargo, tecnologia, empresa ou cidade..."
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") updateParams({ q: searchInput.trim() });
              }}
              InputProps={{
                startAdornment: (
                  <InputAdornment position="start">
                    <SearchIcon color="action" />
                  </InputAdornment>
                ),
              }}
            />
            <Button
              variant="outlined"
              startIcon={<FilterListIcon />}
              onClick={() => setDrawerOpen(true)}
              sx={{ display: { xs: "inline-flex", md: "none" }, whiteSpace: "nowrap" }}
            >
              Filtros{activeChips.length ? ` (${activeChips.length})` : ""}
            </Button>
          </Stack>
        </CardContent>
      </Card>

      <Box
        sx={{
          display: "grid",
          gridTemplateColumns: {
            xs: "1fr",
            md: "240px minmax(0, 1fr)",
            lg: "240px minmax(0, 1fr) minmax(0, 1.05fr)",
          },
          gap: 2.5,
          alignItems: "start",
        }}
      >
        {/* Sidebar Desktop */}
        <Card sx={{ display: { xs: "none", md: "block" }, position: "sticky", top: 88 }}>
          <CardContent sx={{ p: 2.25 }}>
            <FilterControls
              values={values}
              facets={facets}
              onChange={(patch) => updateParams(patch)}
              onReset={resetFilters}
            />
          </CardContent>
        </Card>

        {/* Lista de vagas */}
        <Stack spacing={1.5}>
          <Stack direction="row" justifyContent="space-between" alignItems="center" flexWrap="wrap" gap={1}>
            <Typography variant="subtitle2" color="text.secondary" fontWeight={600}>
              {jobsData ? `${jobsData.total} resultado${jobsData.total !== 1 ? "s" : ""}` : "Carregando..."}
            </Typography>
            <FormControl size="small" sx={{ minWidth: 165 }}>
              <InputLabel>Ordenar</InputLabel>
              <Select label="Ordenar" value={values.ordem} onChange={(e) => updateParams({ ordem: e.target.value })}>
                <MenuItem value="recentes">Mais recentes</MenuItem>
                <MenuItem value="empresa">Empresa (A–Z)</MenuItem>
              </Select>
            </FormControl>
          </Stack>

          {activeChips.length > 0 && (
            <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap>
              {activeChips.map((chip) => (
                <Chip
                  key={chip.key}
                  size="small"
                  label={chip.label}
                  onDelete={() =>
                    updateParams(chip.key === "uf" ? { uf: "", cidade: "" } : { [chip.key]: "" })
                  }
                />
              ))}
            </Stack>
          )}

          {error && <Alert severity="error">{error}</Alert>}

          {loading ? (
            <Stack spacing={1.5}>
              {[0, 1, 2, 3, 4].map((i) => (
                <Skeleton key={i} variant="rounded" height={126} sx={{ borderRadius: 3 }} />
              ))}
            </Stack>
          ) : jobsData && jobsData.items.length === 0 ? (
            <Card>
              <CardContent sx={{ textAlign: "center", py: 6 }}>
                <Typography variant="h6" gutterBottom>
                  Nenhuma vaga com esses filtros
                </Typography>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
                  Tente menos termos, outra área ou limpe os filtros ativos.
                </Typography>
                <Button variant="outlined" onClick={resetFilters}>
                  Limpar busca
                </Button>
              </CardContent>
            </Card>
          ) : (
            <Stack spacing={1.5}>
              {jobsData?.items.map((job) => (
                <JobCard
                  key={job.id}
                  job={job}
                  facets={facets}
                  selected={isWide && selectedId === job.id}
                  onSelect={() => {
                    if (isWide) {
                      setSelectedId(job.id);
                    } else {
                      navigate(`/vaga/${job.id}`);
                    }
                  }}
                />
              ))}
            </Stack>
          )}

          {totalPages > 1 && (
            <Box sx={{ display: "flex", justifyContent: "center", pt: 1 }}>
              <Pagination
                count={totalPages}
                page={page}
                color="primary"
                onChange={(_, p) => {
                  updateParams({ page: p });
                  window.scrollTo({ top: 0, behavior: "smooth" });
                }}
              />
            </Box>
          )}
        </Stack>

        {/* Preview Mestre-Detalhe Desktop */}
        {isWide && (
          <Box sx={{ position: "sticky", top: 88 }}>
            {selectedId ? (
              <JobDetailPanel jobId={selectedId} facets={facets} onJobUpdated={() => void fetchJobs()} />
            ) : (
              <Card>
                <CardContent sx={{ py: 8, textAlign: "center" }}>
                  <Typography color="text.secondary">
                    Selecione uma vaga para ver detalhes, datas de verificação e comentários.
                  </Typography>
                </CardContent>
              </Card>
            )}
          </Box>
        )}
      </Box>

      {/* Drawer Mobile de Filtros */}
      <Drawer anchor="left" open={drawerOpen} onClose={() => setDrawerOpen(false)}>
        <Box sx={{ width: 290, p: 2.5 }}>
          <FilterControls
            values={values}
            facets={facets}
            onChange={(patch) => updateParams(patch)}
            onReset={() => {
              resetFilters();
              setDrawerOpen(false);
            }}
          />
          <Button variant="contained" fullWidth sx={{ mt: 2.5 }} onClick={() => setDrawerOpen(false)}>
            Ver resultados
          </Button>
        </Box>
      </Drawer>
    </Stack>
  );
}
