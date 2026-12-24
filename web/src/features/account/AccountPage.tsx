import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link as RouterLink, Navigate, useNavigate } from "react-router-dom";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Pagination,
  Skeleton,
  Snackbar,
  Stack,
  Tab,
  Tabs,
  TextField,
  Typography,
} from "@mui/material";
import DownloadIcon from "@mui/icons-material/Download";
import { apiRequest, ApiError, setCsrfToken } from "../../api/client";
import type { HistoryResponse } from "../../api/types";
import { CompanyMark } from "../../components/CompanyMark";
import { useAuth } from "../auth/AuthContext";
import { ago, formatDay } from "../../utils/format";

export function AccountPage() {
  const { state, loading: authLoading, refresh } = useAuth();
  const navigate = useNavigate();
  const [tab, setTab] = useState<"historico" | "candidaturas">("historico");
  const [page, setPage] = useState(1);
  const [history, setHistory] = useState<HistoryResponse | null>(null);
  const [nickname, setNickname] = useState("");
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deletePassword, setDeletePassword] = useState("");
  const [deleteError, setDeleteError] = useState("");
  const [snack, setSnack] = useState("");

  useEffect(() => {
    if (state?.user) setNickname(state.user.nickname);
  }, [state?.user]);

  const loadHistory = useCallback(async () => {
    if (!state?.user) return;
    const aba = tab === "candidaturas" ? "&aba=candidaturas" : "";
    try {
      const data = await apiRequest<HistoryResponse>(`/api/v1/account/history?page=${page}${aba}`);
      setHistory(data);
    } catch {
      setSnack("Não foi possível carregar o histórico.");
    }
  }, [state?.user, tab, page]);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  if (authLoading) return <Skeleton variant="rounded" height={240} />;
  if (!state?.accounts_enabled) return <Navigate to="/" replace />;
  if (!state.user) return <Navigate to="/entrar?next=/conta" replace />;

  const saveNickname = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await apiRequest("/api/v1/account/nickname", {
        method: "PATCH",
        body: JSON.stringify({ nickname }),
      });
      await refresh();
      setSnack("Apelido atualizado.");
    } catch (err) {
      setSnack(err instanceof ApiError ? err.message : "Erro ao salvar apelido.");
    }
  };

  const confirmDelete = async (e: FormEvent) => {
    e.preventDefault();
    setDeleteError("");
    try {
      const res = await apiRequest<{ ok: boolean; csrf_token: string }>("/api/v1/account", {
        method: "DELETE",
        body: JSON.stringify({ password: deletePassword }),
      });
      setCsrfToken(res.csrf_token);
      await refresh();
      navigate("/", { replace: true });
    } catch (err) {
      setDeleteError(err instanceof ApiError ? err.message : "Não foi possível excluir a conta.");
    }
  };

  const totalPages = history ? Math.max(1, Math.ceil(history.total / history.page_size)) : 1;

  return (
    <Stack spacing={3} sx={{ maxWidth: 880, mx: "auto" }}>
      <Card>
        <CardContent sx={{ p: { xs: 2.5, sm: 3 } }}>
          <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" alignItems={{ sm: "center" }} spacing={2}>
            <Box>
              <Typography variant="h4">Minha conta</Typography>
              <Typography variant="body2" color="text.secondary">
                {state.user.email}
              </Typography>
            </Box>
            <Stack direction="row" spacing={1.5}>
              <Chip label={`${history?.counts.viewed ?? 0} vagas vistas`} variant="outlined" />
              <Chip label={`${history?.counts.applied ?? 0} candidaturas`} color="success" variant="outlined" />
            </Stack>
          </Stack>
        </CardContent>
      </Card>

      {state.user.is_owner && (
        <Card>
          <CardContent sx={{ p: { xs: 2.5, sm: 3 } }}>
            <Typography variant="subtitle1" fontWeight={700} gutterBottom>
              Perfil mestre
            </Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
              Recurso do dono: seus dados de carreira para gerar currículos e preencher candidaturas.
            </Typography>
            <Button component={RouterLink} to="/conta/perfil" variant="outlined">
              Editar perfil mestre
            </Button>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardContent sx={{ p: { xs: 2.5, sm: 3 } }}>
          <Typography variant="subtitle1" fontWeight={700} gutterBottom>
            Apelido público
          </Typography>
          <Box component="form" onSubmit={(e) => void saveNickname(e)}>
            <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} alignItems={{ sm: "center" }}>
              <TextField
                size="small"
                label="Apelido exibido nos comentários"
                required
                inputProps={{ minLength: 3, maxLength: 24 }}
                value={nickname}
                onChange={(e) => setNickname(e.target.value)}
                sx={{ flexGrow: 1 }}
              />
              <Button type="submit" variant="outlined">
                Salvar apelido
              </Button>
            </Stack>
          </Box>
        </CardContent>
      </Card>

      <Card>
        <Tabs
          value={tab}
          onChange={(_, v) => {
            setTab(v);
            setPage(1);
          }}
          sx={{ borderBottom: 1, borderColor: "divider", px: 2 }}
        >
          <Tab value="historico" label={`Histórico (${history?.counts.viewed ?? 0})`} />
          <Tab value="candidaturas" label={`Candidaturas marcadas (${history?.counts.applied ?? 0})`} />
        </Tabs>
        <CardContent sx={{ p: { xs: 2, sm: 2.5 } }}>
          {!history ? (
            <Skeleton variant="rounded" height={140} />
          ) : history.items.length === 0 ? (
            <Box sx={{ textAlign: "center", py: 5 }}>
              <Typography fontWeight={600} gutterBottom>
                Nada por aqui ainda.
              </Typography>
              <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
                {tab === "candidaturas"
                  ? "As vagas que você marcar como candidaturas aparecem aqui."
                  : "As vagas que você abrir aparecem neste histórico."}
              </Typography>
              <Button component={RouterLink} to="/" variant="outlined">
                Buscar vagas
              </Button>
            </Box>
          ) : (
            <Stack spacing={1.5}>
              {history.items.map((item) => (
                <Card key={item.posting_id} variant="outlined">
                  <CardContent sx={{ p: 2, "&:last-child": { pb: 2 } }}>
                    <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} justifyContent="space-between" alignItems={{ sm: "center" }}>
                      <Stack direction="row" spacing={1.5} alignItems="center" sx={{ minWidth: 0 }}>
                        <CompanyMark name={item.company} size={40} />
                        <Box sx={{ minWidth: 0 }}>
                          <Typography
                            variant="subtitle2"
                            fontWeight={700}
                            component={item.status !== "removed" ? RouterLink : "span"}
                            to={item.status !== "removed" ? `/vaga/${item.posting_id}` : undefined}
                            sx={{ textDecoration: "none", color: "text.primary", "&:hover": { color: "primary.main" } }}
                          >
                            {item.title}
                          </Typography>
                          <Typography variant="caption" color="text.secondary" display="block">
                            {item.company} · {item.location}
                          </Typography>
                        </Box>
                      </Stack>
                      <Stack alignItems={{ xs: "flex-start", sm: "flex-end" }} spacing={0.5}>
                        <Chip
                          size="small"
                          color={item.status === "open" ? "success" : "default"}
                          label={
                            item.status === "open"
                              ? "Ainda aberta"
                              : item.status === "closed"
                                ? "Provavelmente encerrada"
                                : "Removida do catálogo"
                          }
                        />
                        <Typography variant="caption" color="text.secondary">
                          Visto {ago(item.last_view)} · {item.views}×
                          {item.applied_at ? ` · candidatura em ${formatDay(item.applied_at)}` : ""}
                        </Typography>
                      </Stack>
                    </Stack>
                  </CardContent>
                </Card>
              ))}
            </Stack>
          )}
          {totalPages > 1 && (
            <Box sx={{ display: "flex", justifyContent: "center", mt: 2.5 }}>
              <Pagination count={totalPages} page={page} color="primary" onChange={(_, p) => setPage(p)} />
            </Box>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardContent sx={{ p: { xs: 2.5, sm: 3 } }}>
          <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" alignItems={{ sm: "center" }} spacing={2}>
            <Box>
              <Typography variant="subtitle1" fontWeight={700}>
                Seus dados (LGPD)
              </Typography>
              <Typography variant="body2" color="text.secondary">
                Baixe uma cópia completa em JSON ou exclua permanentemente sua conta e histórico.
              </Typography>
            </Box>
            <Stack direction={{ xs: "column", sm: "row" }} spacing={1.25}>
              <Button component="a" href="/api/v1/account/export" variant="outlined" startIcon={<DownloadIcon />}>
                Exportar JSON
              </Button>
              <Button color="error" variant="outlined" onClick={() => setDeleteOpen(true)}>
                Excluir conta
              </Button>
            </Stack>
          </Stack>
        </CardContent>
      </Card>

      <Dialog open={deleteOpen} onClose={() => setDeleteOpen(false)} scroll="paper" fullWidth maxWidth="xs">
        <Box component="form" onSubmit={(e) => void confirmDelete(e)}>
          <DialogTitle>Excluir conta definitivamente</DialogTitle>
          <DialogContent dividers>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
              Esta ação apaga imediatamente sua conta, histórico de vagas e comentários. Não pode ser desfeita.
            </Typography>
            {deleteError && <Alert severity="error" sx={{ mb: 2 }}>{deleteError}</Alert>}
            <TextField
              label="Confirme sua senha"
              type="password"
              required
              fullWidth
              autoComplete="current-password"
              value={deletePassword}
              onChange={(e) => setDeletePassword(e.target.value)}
            />
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setDeleteOpen(false)}>Cancelar</Button>
            <Button type="submit" color="error" variant="contained">
              Confirmar exclusão
            </Button>
          </DialogActions>
        </Box>
      </Dialog>

      <Snackbar open={Boolean(snack)} autoHideDuration={3500} onClose={() => setSnack("")} message={snack} />
    </Stack>
  );
}
