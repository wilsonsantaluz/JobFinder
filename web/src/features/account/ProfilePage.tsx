import { useEffect, useState } from "react";
import { Link as RouterLink, Navigate } from "react-router-dom";
import { Alert, Button, Card, CardContent, Skeleton, Stack, TextField, Typography } from "@mui/material";
import { apiRequest, ApiError } from "../../api/client";
import type { ProfileResponse } from "../../api/types";
import { useAuth } from "../auth/AuthContext";
import { formatDay } from "../../utils/format";

/** Perfil mestre (recurso do dono): base de dados para gerar currículos e preencher candidaturas. Editor JSON por enquanto. */
export function ProfilePage() {
  const { state, loading: authLoading } = useAuth();
  const [text, setText] = useState("");
  const [updatedAt, setUpdatedAt] = useState<number | null>(null);
  const [message, setMessage] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [loaded, setLoaded] = useState(false);
  const isOwner = Boolean(state?.user?.is_owner);

  useEffect(() => {
    if (!isOwner) return;
    apiRequest<ProfileResponse>("/api/v1/me/profile")
      .then((data) => {
        setText(JSON.stringify(data.profile, null, 2));
        setUpdatedAt(data.updated_at);
        setLoaded(true);
      })
      .catch(() => setMessage({ kind: "error", text: "Não foi possível carregar o perfil." }));
  }, [isOwner]);

  if (authLoading) return <Skeleton variant="rounded" height={240} />;
  if (!state?.user) return <Navigate to="/entrar?next=/conta/perfil" replace />;
  if (!isOwner) return <Navigate to="/conta" replace />;

  const save = async () => {
    let profile: unknown;
    try {
      profile = JSON.parse(text);
    } catch {
      setMessage({ kind: "error", text: "JSON inválido: confira vírgulas e aspas." });
      return;
    }
    try {
      const data = await apiRequest<ProfileResponse>("/api/v1/me/profile", { method: "PUT", body: JSON.stringify({ profile }) });
      setText(JSON.stringify(data.profile, null, 2));
      setUpdatedAt(data.updated_at);
      setMessage({ kind: "success", text: "Perfil salvo." });
    } catch (err) {
      setMessage({ kind: "error", text: err instanceof ApiError ? err.message : "Erro ao salvar o perfil." });
    }
  };

  return (
    <Stack spacing={3} sx={{ maxWidth: 880, mx: "auto" }}>
      <Card>
        <CardContent sx={{ p: { xs: 2.5, sm: 3 } }}>
          <Typography variant="h4">Perfil mestre</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            Visível só para você. Guarde aqui fatos reais sobre sua carreira (experiências, formação, habilidades, preferências e respostas
            prontas). Currículos e candidaturas futuras só reorganizam e destacam o que está aqui, sem inventar nada.
            {updatedAt ? ` Última atualização: ${formatDay(updatedAt)}.` : ""}
          </Typography>
          {message && (
            <Alert severity={message.kind} sx={{ mb: 2 }} onClose={() => setMessage(null)}>
              {message.text}
            </Alert>
          )}
          {!loaded && !message ? (
            <Skeleton variant="rounded" height={360} />
          ) : (
            <TextField
              multiline
              fullWidth
              minRows={16}
              maxRows={32}
              value={text}
              onChange={(e) => setText(e.target.value)}
              inputProps={{ spellCheck: false, "aria-label": "Perfil em JSON", style: { fontFamily: "monospace", fontSize: 13 } }}
            />
          )}
          <Stack direction="row" spacing={1.5} sx={{ mt: 2 }}>
            <Button variant="contained" onClick={() => void save()} disabled={!loaded}>
              Salvar perfil
            </Button>
            <Button component={RouterLink} to="/conta" variant="text">
              Voltar à conta
            </Button>
          </Stack>
        </CardContent>
      </Card>
    </Stack>
  );
}
