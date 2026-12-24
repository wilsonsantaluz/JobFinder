import { useEffect, useState, type FormEvent } from "react";
import { Link as RouterLink } from "react-router-dom";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  Divider,
  Link,
  Skeleton,
  Snackbar,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import FlagOutlinedIcon from "@mui/icons-material/FlagOutlined";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";
import { apiRequest, ApiError } from "../../api/client";
import type { FacetsResponse, JobDetail } from "../../api/types";
import { CompanyMark } from "../../components/CompanyMark";
import { useAuth } from "../auth/AuthContext";
import { ago, formatDay, formatPlace } from "../../utils/format";

interface Props {
  jobId: number;
  facets: FacetsResponse | null;
  standalone?: boolean;
  onJobUpdated?: () => void;
}

export function JobDetailPanel({ jobId, facets, standalone = false, onJobUpdated }: Props) {
  const { state: auth } = useAuth();
  const [job, setJob] = useState<JobDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [commentBody, setCommentBody] = useState("");
  const [commentError, setCommentError] = useState("");
  const [busy, setBusy] = useState(false);
  const [snack, setSnack] = useState("");

  const loadJob = async () => {
    setLoading(true);
    setError("");
    try {
      const data = await apiRequest<JobDetail>(`/api/v1/jobs/${jobId}`);
      setJob(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Erro ao carregar a vaga.");
      setJob(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadJob();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId, auth?.user?.id]);

  const toggleApplied = async () => {
    if (!job || !auth?.user) return;
    const next = !job.visit?.applied_at;
    setBusy(true);
    try {
      const res = await apiRequest<{ ok: boolean; applied_at: number | null }>(`/api/v1/jobs/${job.id}/applied`, {
        method: "POST",
        body: JSON.stringify({ applied: next }),
      });
      setJob((prev) =>
        prev
          ? {
              ...prev,
              visit: {
                first_view: prev.visit?.first_view ?? Date.now() / 1000,
                last_view: prev.visit?.last_view ?? Date.now() / 1000,
                views: prev.visit?.views ?? 1,
                clicked_at: prev.visit?.clicked_at ?? null,
                applied_at: res.applied_at,
              },
            }
          : prev,
      );
      setSnack(next ? "Candidatura marcada no seu histórico." : "Marcação de candidatura removida.");
      onJobUpdated?.();
    } catch (err) {
      setSnack(err instanceof ApiError ? err.message : "Não foi possível atualizar.");
    } finally {
      setBusy(false);
    }
  };

  const submitComment = async (e: FormEvent) => {
    e.preventDefault();
    if (!job) return;
    setCommentError("");
    setBusy(true);
    try {
      await apiRequest(`/api/v1/jobs/${job.id}/comments`, {
        method: "POST",
        body: JSON.stringify({ body: commentBody }),
      });
      setCommentBody("");
      setSnack("Comentário publicado.");
      await loadJob();
      onJobUpdated?.();
    } catch (err) {
      setCommentError(err instanceof ApiError ? err.message : "Não foi possível publicar.");
    } finally {
      setBusy(false);
    }
  };

  const deleteComment = async (cid: number) => {
    try {
      await apiRequest(`/api/v1/comments/${cid}`, { method: "DELETE" });
      setSnack("Comentário excluído.");
      await loadJob();
      onJobUpdated?.();
    } catch (err) {
      setSnack(err instanceof ApiError ? err.message : "Não foi possível excluir.");
    }
  };

  const reportComment = async (cid: number) => {
    try {
      await apiRequest(`/api/v1/comments/${cid}/report`, { method: "POST", body: JSON.stringify({ reason: "" }) });
      setSnack("Denúncia registrada.");
      await loadJob();
    } catch (err) {
      setSnack(err instanceof ApiError ? err.message : "Não foi possível denunciar.");
    }
  };

  if (loading) {
    return (
      <Card>
        <CardContent sx={{ p: 3 }}>
          <Stack spacing={2}>
            <Skeleton variant="text" width="70%" height={36} />
            <Skeleton variant="text" width="45%" />
            <Skeleton variant="rounded" height={44} width={220} />
            <Skeleton variant="rounded" height={160} />
          </Stack>
        </CardContent>
      </Card>
    );
  }

  if (error || !job) {
    return <Alert severity="warning">{error || "Vaga não encontrada."}</Alert>;
  }

  const modeLabel = facets?.labels.modo[job.remote] || job.remote;
  const levelLabel = facets?.labels.nivel[job.seniority] || job.seniority;
  const familyLabel = facets?.labels.familia[job.family] || job.family;

  return (
    <Card>
      <CardContent sx={{ p: { xs: 2.5, md: 3 } }}>
        <Stack direction="row" spacing={2} alignItems="flex-start">
          <CompanyMark name={job.company} size={52} />
          <Box sx={{ flexGrow: 1, minWidth: 0 }}>
            <Typography variant={standalone ? "h4" : "h5"} sx={{ lineHeight: 1.2 }}>
              {job.title}
            </Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
              <Link component={RouterLink} to={`/?empresa=${encodeURIComponent(job.company)}`} fontWeight={600}>
                {job.company}
              </Link>
              {" · "}
              {formatPlace(job)}
            </Typography>
            <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap sx={{ mt: 1.5 }}>
              {job.remote && (
                <Chip size="small" label={modeLabel} color={job.remote === "remote" ? "success" : "default"} />
              )}
              {job.seniority && <Chip size="small" label={levelLabel} variant="outlined" />}
              {job.family && <Chip size="small" label={familyLabel} />}
              {job.tags.map((t) => (
                <Chip key={t} size="small" label={t} variant="outlined" />
              ))}
            </Stack>
          </Box>
        </Stack>

        {job.status !== "open" && (
          <Alert severity="warning" sx={{ mt: 2 }}>
            Esta vaga não aparece mais na listagem oficial da empresa
            {job.closed_at ? ` (desde ${formatDay(job.closed_at)})` : ""}. Provavelmente foi encerrada.
          </Alert>
        )}

        <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} alignItems={{ sm: "center" }} sx={{ mt: 2.5 }}>
          {job.can_apply && (
            <Button
              component="a"
              href={`/ir/${job.id}`}
              target="_blank"
              rel="nofollow noopener noreferrer"
              variant="contained"
              endIcon={<OpenInNewIcon fontSize="small" />}
            >
              Ver vaga no site da empresa
            </Button>
          )}
          {!standalone && (
            <Button component={RouterLink} to={`/vaga/${job.id}`} variant="outlined">
              Abrir página completa
            </Button>
          )}
        </Stack>

        {auth?.accounts_enabled && (
          <Box sx={{ mt: 2.5, p: 2, borderRadius: 2, bgcolor: "background.default", border: 1, borderColor: "divider" }}>
            {!auth.user ? (
              <Typography variant="body2">
                <strong>Guarde seu histórico.</strong>{" "}
                <Link component={RouterLink} to="/cadastro">
                  Crie uma conta gratuita
                </Link>{" "}
                ou{" "}
                <Link component={RouterLink} to={`/entrar?next=${encodeURIComponent(`/vaga/${job.id}`)}`}>
                  entre
                </Link>{" "}
                para lembrar das vagas vistas e marcar candidaturas.
              </Typography>
            ) : (
              <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} justifyContent="space-between" alignItems={{ sm: "center" }}>
                <Box>
                  <Typography variant="body2" color="text.secondary">
                    {job.visit ? `Você viu esta vaga em ${formatDay(job.visit.first_view)}` : "Visualização registrada agora"}
                    {job.visit?.clicked_at ? ` · abriu no site oficial em ${formatDay(job.visit.clicked_at)}` : ""}
                  </Typography>
                  {job.visit?.applied_at && (
                    <Stack direction="row" spacing={0.5} alignItems="center" sx={{ mt: 0.5 }}>
                      <CheckCircleIcon color="success" sx={{ fontSize: 16 }} />
                      <Typography variant="caption" color="success.main" fontWeight={700}>
                        Você marcou que se candidatou em {formatDay(job.visit.applied_at)}
                      </Typography>
                    </Stack>
                  )}
                </Box>
                <Button variant="outlined" size="small" disabled={busy} onClick={() => void toggleApplied()}>
                  {job.visit?.applied_at ? "Desmarcar candidatura" : "Marquei que me candidatei"}
                </Button>
              </Stack>
            )}
          </Box>
        )}

        {job.description && (
          <Box sx={{ mt: 3 }}>
            <Typography variant="subtitle1" fontWeight={700} gutterBottom>
              Resumo do anúncio
            </Typography>
            <Typography variant="body2" color="text.secondary" sx={{ whiteSpace: "pre-line", lineHeight: 1.7 }}>
              {job.description}
            </Typography>
          </Box>
        )}

        <Divider sx={{ my: 2.5 }} />

        <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr 1fr", sm: "repeat(4, 1fr)" }, gap: 2 }}>
          <Box>
            <Typography variant="caption" color="text.secondary">Publicada</Typography>
            <Typography variant="body2" fontWeight={600}>
              {job.posted_at ? formatDay(job.posted_at) : "não informado"}
            </Typography>
          </Box>
          <Box>
            <Typography variant="caption" color="text.secondary">Vista pela 1ª vez</Typography>
            <Typography variant="body2" fontWeight={600}>{formatDay(job.first_seen)}</Typography>
          </Box>
          <Box>
            <Typography variant="caption" color="text.secondary">Última verificação</Typography>
            <Typography variant="body2" fontWeight={600}>{ago(job.last_seen)}</Typography>
          </Box>
          <Box>
            <Typography variant="caption" color="text.secondary">Fonte</Typography>
            <Typography variant="body2" fontWeight={600} sx={{ textTransform: "capitalize" }}>
              {job.ats}
            </Typography>
          </Box>
        </Box>

        {job.comments_enabled && (
          <>
            <Divider sx={{ my: 2.5 }} />
            <Box id="comentarios">
              <Typography variant="subtitle1" fontWeight={700} gutterBottom>
                Comentários ({job.comments.length})
              </Typography>
              <Stack spacing={1.5} sx={{ mb: 2 }}>
                {job.comments.length === 0 ? (
                  <Typography variant="body2" color="text.secondary">
                    Ninguém comentou ainda. Já passou por este processo seletivo? Conte como foi.
                  </Typography>
                ) : (
                  job.comments.map((c) => (
                    <Box key={c.id} sx={{ p: 1.5, borderRadius: 2, border: 1, borderColor: "divider" }}>
                      <Stack direction="row" justifyContent="space-between" alignItems="center">
                        <Stack direction="row" spacing={1} alignItems="center">
                          <Typography variant="subtitle2" fontWeight={700}>{c.nickname}</Typography>
                          <Typography variant="caption" color="text.secondary">{ago(c.created_at)}</Typography>
                        </Stack>
                        {c.is_mine ? (
                          <Button size="small" color="error" startIcon={<DeleteOutlineIcon fontSize="small" />} onClick={() => void deleteComment(c.id)}>
                            Excluir
                          </Button>
                        ) : auth?.user ? (
                          <Button size="small" sx={{ color: "text.secondary" }} startIcon={<FlagOutlinedIcon fontSize="small" />} onClick={() => void reportComment(c.id)}>
                            Denunciar
                          </Button>
                        ) : null}
                      </Stack>
                      <Typography variant="body2" sx={{ mt: 0.75, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
                        {c.body}
                      </Typography>
                    </Box>
                  ))
                )}
              </Stack>

              {!auth?.user ? (
                <Typography variant="body2" color="text.secondary">
                  <Link component={RouterLink} to={`/entrar?next=${encodeURIComponent(`/vaga/${job.id}`)}`}>Entre</Link> ou{" "}
                  <Link component={RouterLink} to="/cadastro">crie uma conta</Link> para comentar.
                </Typography>
              ) : !auth.user.nickname ? (
                <Typography variant="body2" color="text.secondary">
                  Defina um apelido público em <Link component={RouterLink} to="/conta">Minha conta</Link> para comentar.
                </Typography>
              ) : !auth.user.banned ? (
                <Box component="form" onSubmit={(e) => void submitComment(e)}>
                  {commentError && <Alert severity="error" sx={{ mb: 1.5 }}>{commentError}</Alert>}
                  <TextField
                    label={`Seu comentário como ${auth.user.nickname}`}
                    placeholder="Experiência com a empresa ou processo seletivo. Sem links, e-mails ou telefones."
                    multiline
                    minRows={3}
                    fullWidth
                    required
                    inputProps={{ minLength: auth.comment_min, maxLength: auth.comment_max }}
                    value={commentBody}
                    onChange={(e) => setCommentBody(e.target.value)}
                  />
                  <Button type="submit" variant="contained" size="small" disabled={busy} sx={{ mt: 1.25 }}>
                    Publicar comentário
                  </Button>
                </Box>
              ) : null}
            </Box>
          </>
        )}
      </CardContent>
      <Snackbar open={Boolean(snack)} autoHideDuration={3500} onClose={() => setSnack("")} message={snack} />
    </Card>
  );
}
