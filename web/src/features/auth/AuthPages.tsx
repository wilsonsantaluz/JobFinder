import { useState, type FormEvent } from "react";
import { Link as RouterLink, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Checkbox,
  FormControlLabel,
  Link,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import { apiRequest, ApiError } from "../../api/client";
import type { AuthResultResponse } from "../../api/types";
import { useAuth } from "./AuthContext";
import { TurnstileField } from "./TurnstileField";

function safeNext(value: string | null): string {
  if (value && value.startsWith("/") && !value.startsWith("//") && !value.includes("\\")) return value;
  return "/";
}

function RecoveryCodeView({ code, headline }: { code: string; headline: string }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
    } catch {
      // clipboard unavailable
    }
  };
  return (
    <Box sx={{ maxWidth: 480, mx: "auto", py: 3 }}>
      <Card>
        <CardContent sx={{ p: { xs: 3, sm: 4 } }}>
          <Typography variant="h4" gutterBottom>
            {headline}
          </Typography>
          <Alert severity="warning" sx={{ mb: 2.5 }}>
            <strong>Guarde este código agora.</strong> Ele é a única forma de recuperar sua senha e não será exibido novamente.
          </Alert>
          <Box
            sx={{
              p: 2,
              mb: 2.5,
              borderRadius: 2,
              border: 1,
              borderColor: "divider",
              bgcolor: "background.default",
              textAlign: "center",
              fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
              fontSize: "1.15rem",
              fontWeight: 700,
              letterSpacing: "0.06em",
            }}
          >
            {code}
          </Box>
          <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
            <Button variant="outlined" startIcon={<ContentCopyIcon />} onClick={() => void copy()} fullWidth>
              {copied ? "Copiado!" : "Copiar código"}
            </Button>
            <Button component={RouterLink} to="/" variant="contained" fullWidth>
              Explorar vagas
            </Button>
          </Stack>
        </CardContent>
      </Card>
    </Box>
  );
}

export function LoginPage() {
  const { state, applyAuthResult } = useAuth();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const nxt = safeNext(params.get("next"));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (state?.accounts_enabled === false) return <Navigate to="/" replace />;
  if (state?.user) return <Navigate to="/conta" replace />;

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const res = await apiRequest<AuthResultResponse>("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      applyAuthResult(res);
      navigate(nxt, { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Não foi possível entrar agora.");
      setPassword("");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Box sx={{ maxWidth: 440, mx: "auto", py: { xs: 2, md: 4 } }}>
      <Card>
        <CardContent sx={{ p: { xs: 3, sm: 4 } }}>
          <Typography variant="h4" gutterBottom>
            Entrar
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2.5 }}>
            Acesse seu histórico de vagas e candidaturas marcadas.
          </Typography>
          {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
          <Box component="form" onSubmit={(e) => void onSubmit(e)}>
            <Stack spacing={2}>
              <TextField
                label="E-mail"
                type="email"
                required
                fullWidth
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
              <TextField
                label="Senha"
                type="password"
                required
                fullWidth
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              <Button type="submit" variant="contained" size="large" disabled={busy}>
                {busy ? "Entrando..." : "Entrar"}
              </Button>
            </Stack>
          </Box>
          <Stack direction="row" justifyContent="space-between" sx={{ mt: 2.5 }}>
            <Link component={RouterLink} to="/cadastro" variant="body2">
              Criar conta
            </Link>
            <Link component={RouterLink} to="/recuperar" variant="body2">
              Esqueci a senha
            </Link>
          </Stack>
        </CardContent>
      </Card>
    </Box>
  );
}

export function RegisterPage() {
  const { state, applyAuthResult } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [nickname, setNickname] = useState("");
  const [accepted, setAccepted] = useState(false);
  const [turnstileToken, setTurnstileToken] = useState("");
  const [recoveryCode, setRecoveryCode] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (recoveryCode) return <RecoveryCodeView code={recoveryCode} headline="Conta criada!" />;
  if (state?.accounts_enabled === false) return <Navigate to="/" replace />;
  if (state?.user) return <Navigate to="/conta" replace />;

  const minPw = state?.min_password ?? 6;
  const maxPw = state?.max_password ?? 200;

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const res = await apiRequest<AuthResultResponse>("/api/v1/auth/register", {
        method: "POST",
        body: JSON.stringify({
          email,
          password,
          nickname,
          accepted_terms: accepted,
          turnstile_token: turnstileToken,
        }),
      });
      applyAuthResult(res);
      setRecoveryCode(res.recovery_code || "");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Não foi possível criar a conta.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Box sx={{ maxWidth: 460, mx: "auto", py: { xs: 2, md: 4 } }}>
      <Card>
        <CardContent sx={{ p: { xs: 3, sm: 4 } }}>
          <Typography variant="h4" gutterBottom>
            Criar conta gratuita
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2.5 }}>
            Grátis e sem e-mail de confirmação. Guarde o histórico das vagas que você viu e marque onde se candidatou.
          </Typography>
          {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
          <Box component="form" onSubmit={(e) => void onSubmit(e)}>
            <Stack spacing={2}>
              <TextField label="E-mail" type="email" required fullWidth autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
              <TextField
                label={`Senha (mínimo ${minPw} caracteres)`}
                type="password"
                required
                fullWidth
                autoComplete="new-password"
                inputProps={{ minLength: minPw, maxLength: maxPw }}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              <TextField
                label="Apelido público"
                helperText="Exibido nos seus comentários; seu e-mail nunca aparece."
                required
                fullWidth
                autoComplete="nickname"
                inputProps={{ minLength: 3, maxLength: 24 }}
                value={nickname}
                onChange={(e) => setNickname(e.target.value)}
              />
              {state?.turnstile_sitekey && <TurnstileField sitekey={state.turnstile_sitekey} onToken={setTurnstileToken} />}
              <FormControlLabel
                control={<Checkbox checked={accepted} onChange={(e) => setAccepted(e.target.checked)} required />}
                label={
                  <Typography variant="body2">
                    Li e aceito a{" "}
                    <Link component={RouterLink} to="/privacidade" target="_blank">
                      política de privacidade e os termos
                    </Link>
                    .
                  </Typography>
                }
              />
              <Button type="submit" variant="contained" size="large" disabled={busy}>
                {busy ? "Criando conta..." : "Criar conta gratuita"}
              </Button>
            </Stack>
          </Box>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 2.5, textAlign: "center" }}>
            Já tem conta?{" "}
            <Link component={RouterLink} to="/entrar">
              Entrar
            </Link>
          </Typography>
        </CardContent>
      </Card>
    </Box>
  );
}

export function RecoverPage() {
  const { state, applyAuthResult } = useAuth();
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [newCode, setNewCode] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (newCode) return <RecoveryCodeView code={newCode} headline="Senha redefinida" />;
  if (state?.accounts_enabled === false) return <Navigate to="/" replace />;
  if (state?.user) return <Navigate to="/conta" replace />;

  const minPw = state?.min_password ?? 6;
  const maxPw = state?.max_password ?? 200;

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const res = await apiRequest<AuthResultResponse>("/api/v1/auth/recover", {
        method: "POST",
        body: JSON.stringify({ email, code, password }),
      });
      applyAuthResult(res);
      setNewCode(res.recovery_code || "");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Não foi possível redefinir a senha.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Box sx={{ maxWidth: 460, mx: "auto", py: { xs: 2, md: 4 } }}>
      <Card>
        <CardContent sx={{ p: { xs: 3, sm: 4 } }}>
          <Typography variant="h4" gutterBottom>
            Recuperar acesso
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2.5 }}>
            Informe o código mostrado quando você criou a conta para definir uma nova senha.
          </Typography>
          {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
          <Box component="form" onSubmit={(e) => void onSubmit(e)}>
            <Stack spacing={2}>
              <TextField label="E-mail" type="email" required fullWidth autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
              <TextField
                label="Código de recuperação"
                placeholder="XXXXXX-XXXXXX-XXXXXX-XXXXXX"
                required
                fullWidth
                autoComplete="off"
                value={code}
                onChange={(e) => setCode(e.target.value)}
              />
              <TextField
                label={`Nova senha (mínimo ${minPw} caracteres)`}
                type="password"
                required
                fullWidth
                autoComplete="new-password"
                inputProps={{ minLength: minPw, maxLength: maxPw }}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              <Button type="submit" variant="contained" size="large" disabled={busy}>
                {busy ? "Redefinindo..." : "Redefinir senha"}
              </Button>
            </Stack>
          </Box>
        </CardContent>
      </Card>
    </Box>
  );
}
