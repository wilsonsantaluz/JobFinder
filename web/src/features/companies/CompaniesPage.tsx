import { useEffect, useState } from "react";
import { Link as RouterLink } from "react-router-dom";
import {
  Alert,
  Box,
  Card,
  CardActionArea,
  CardContent,
  InputAdornment,
  Skeleton,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import SearchIcon from "@mui/icons-material/Search";
import { apiRequest } from "../../api/client";
import type { CompanyItem } from "../../api/types";
import { CompanyMark } from "../../components/CompanyMark";
import { ago } from "../../utils/format";

export function CompaniesPage() {
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<CompanyItem[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const qs = query.trim() ? `?q=${encodeURIComponent(query.trim())}` : "";
      apiRequest<CompanyItem[]>(`/api/v1/companies${qs}`)
        .then((data) => {
          setItems(data);
          setError("");
        })
        .catch(() => setError("Não foi possível carregar as empresas."));
    }, 200);
    return () => window.clearTimeout(timer);
  }, [query]);

  return (
    <Stack spacing={3}>
      <Box>
        <Typography variant="h3" gutterBottom>
          Empresas com vagas abertas
        </Typography>
        <Typography variant="body1" color="text.secondary">
          Explore os empregadores acompanhados pelo JobFinder e filtre suas oportunidades.
        </Typography>
      </Box>

      <TextField
        placeholder="Filtrar empresas..."
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        sx={{ maxWidth: 480 }}
        InputProps={{
          startAdornment: (
            <InputAdornment position="start">
              <SearchIcon color="action" />
            </InputAdornment>
          ),
        }}
      />

      {error && <Alert severity="error">{error}</Alert>}

      {items === null ? (
        <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", sm: "repeat(2, 1fr)", md: "repeat(3, 1fr)", lg: "repeat(4, 1fr)" }, gap: 2 }}>
          {[0, 1, 2, 3, 4, 5, 6, 7].map((i) => (
            <Skeleton key={i} variant="rounded" height={110} sx={{ borderRadius: 3 }} />
          ))}
        </Box>
      ) : items.length === 0 ? (
        <Card>
          <CardContent sx={{ textAlign: "center", py: 6 }}>
            <Typography color="text.secondary">Nenhuma empresa encontrada.</Typography>
          </CardContent>
        </Card>
      ) : (
        <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", sm: "repeat(2, 1fr)", md: "repeat(3, 1fr)", lg: "repeat(4, 1fr)" }, gap: 2 }}>
          {items.map((co) => (
            <Card key={co.company} sx={{ "&:hover": { borderColor: "primary.main" } }}>
              <CardActionArea component={RouterLink} to={`/?empresa=${encodeURIComponent(co.company)}`} sx={{ p: 2.25, height: "100%" }}>
                <Stack spacing={1.25}>
                  <CompanyMark name={co.company} size={42} />
                  <Box>
                    <Typography variant="subtitle1" fontWeight={700} noWrap>
                      {co.company}
                    </Typography>
                    <Typography variant="caption" color="text.secondary">
                      {co.count} vaga{co.count !== 1 ? "s" : ""} · última {ago(co.latest)}
                    </Typography>
                  </Box>
                </Stack>
              </CardActionArea>
            </Card>
          ))}
        </Box>
      )}
    </Stack>
  );
}
