import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Card, CardContent, Button, Typography } from "@mui/material";
import { Link as RouterLink } from "react-router-dom";
import { PublicLayout } from "./components/PublicLayout";
import { AuthProvider } from "./features/auth/AuthContext";
import { LoginPage, RecoverPage, RegisterPage } from "./features/auth/AuthPages";
import { JobsPage } from "./features/jobs/JobsPage";
import { JobDetailPage } from "./features/jobs/JobDetailPage";
import { CompaniesPage } from "./features/companies/CompaniesPage";
import { AccountPage } from "./features/account/AccountPage";
import { ProfilePage } from "./features/account/ProfilePage";
import { AboutPage } from "./features/info/AboutPage";
import { PrivacyPage } from "./features/info/PrivacyPage";

function NotFoundPage() {
  return (
    <Card sx={{ maxWidth: 480, mx: "auto", my: 6 }}>
      <CardContent sx={{ textAlign: "center", p: 4 }}>
        <Typography variant="h4" gutterBottom>
          Página não encontrada
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 3 }}>
          O endereço acessado não existe ou foi movido.
        </Typography>
        <Button component={RouterLink} to="/" variant="contained">
          Voltar para as vagas
        </Button>
      </CardContent>
    </Card>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <PublicLayout>
          <Routes>
            <Route path="/" element={<JobsPage />} />
            <Route path="/vaga/:id" element={<JobDetailPage />} />
            <Route path="/empresas" element={<CompaniesPage />} />
            <Route path="/sobre" element={<AboutPage />} />
            <Route path="/privacidade" element={<PrivacyPage />} />
            <Route path="/entrar" element={<LoginPage />} />
            <Route path="/cadastro" element={<RegisterPage />} />
            <Route path="/recuperar" element={<RecoverPage />} />
            <Route path="/conta" element={<AccountPage />} />
            <Route path="/conta/perfil" element={<ProfilePage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
        </PublicLayout>
      </AuthProvider>
    </BrowserRouter>
  );
}
