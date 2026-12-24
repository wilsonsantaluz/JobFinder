import { useState, type ReactNode } from "react";
import { Link as RouterLink, useLocation } from "react-router-dom";
import {
  AppBar,
  Box,
  Button,
  Container,
  Divider,
  Drawer,
  IconButton,
  List,
  ListItemButton,
  ListItemText,
  Stack,
  Toolbar,
  Tooltip,
  Typography,
} from "@mui/material";
import DarkModeOutlinedIcon from "@mui/icons-material/DarkModeOutlined";
import LightModeOutlinedIcon from "@mui/icons-material/LightModeOutlined";
import MenuIcon from "@mui/icons-material/Menu";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";
import { useThemeMode } from "../theme/ThemeModeContext";
import { useAuth } from "../features/auth/AuthContext";
import { BrandLogo } from "./BrandLogo";
import { PROJECT_URL } from "../utils/format";

const NAV_ITEMS = [
  { to: "/", label: "Vagas" },
  { to: "/empresas", label: "Empresas" },
  { to: "/sobre", label: "Como funciona" },
];

export function PublicLayout({ children }: { children: ReactNode }) {
  const { mode, toggleMode } = useThemeMode();
  const { state, logout } = useAuth();
  const location = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <Box sx={{ minHeight: "100vh", display: "flex", flexDirection: "column" }}>
      <AppBar position="sticky">
        <Container maxWidth="xl">
          <Toolbar disableGutters sx={{ gap: 2, minHeight: { xs: 62, md: 68 } }}>
            <Box component={RouterLink} to="/" sx={{ textDecoration: "none", mr: { xs: "auto", md: 2 } }}>
              <BrandLogo size={34} />
            </Box>

            <Stack direction="row" spacing={0.5} sx={{ display: { xs: "none", md: "flex" }, flexGrow: 1 }}>
              {NAV_ITEMS.map((item) => {
                const active = item.to === "/" ? location.pathname === "/" || location.pathname.startsWith("/vaga/") : location.pathname === item.to;
                return (
                  <Button
                    key={item.to}
                    component={RouterLink}
                    to={item.to}
                    color={active ? "primary" : "inherit"}
                    sx={{
                      color: active ? "primary.main" : "text.secondary",
                      fontWeight: active ? 700 : 600,
                      px: 1.5,
                    }}
                  >
                    {item.label}
                  </Button>
                );
              })}
              <Button
                component="a"
                href={PROJECT_URL}
                target="_blank"
                rel="noopener noreferrer"
                endIcon={<OpenInNewIcon sx={{ fontSize: 15 }} />}
                sx={{ color: "text.secondary", px: 1.5 }}
              >
                GitHub
              </Button>
            </Stack>

            <Stack direction="row" spacing={1} alignItems="center">
              <Tooltip title={mode === "light" ? "Ativar tema escuro" : "Ativar tema claro"}>
                <IconButton onClick={toggleMode} color="inherit" aria-label="Alternar tema">
                  {mode === "light" ? <DarkModeOutlinedIcon fontSize="small" /> : <LightModeOutlinedIcon fontSize="small" />}
                </IconButton>
              </Tooltip>

              {state?.accounts_enabled && state.user && (
                <Stack direction="row" spacing={1} alignItems="center" sx={{ display: { xs: "none", sm: "flex" } }}>
                  <Button component={RouterLink} to="/conta" variant="outlined" size="small">
                    Minha conta
                  </Button>
                  <Button onClick={() => void logout()} size="small" sx={{ color: "text.secondary" }}>
                    Sair
                  </Button>
                </Stack>
              )}
              {state?.accounts_enabled && !state.user && (
                <Stack direction="row" spacing={1} alignItems="center" sx={{ display: { xs: "none", sm: "flex" } }}>
                  <Button component={RouterLink} to="/entrar" size="small" sx={{ color: "text.secondary" }}>
                    Entrar
                  </Button>
                  <Button component={RouterLink} to="/cadastro" variant="contained" size="small">
                    Criar conta
                  </Button>
                </Stack>
              )}

              <IconButton
                onClick={() => setMenuOpen(true)}
                color="inherit"
                aria-label="Abrir menu"
                sx={{ display: { xs: "inline-flex", md: "none" } }}
              >
                <MenuIcon />
              </IconButton>
            </Stack>
          </Toolbar>
        </Container>
      </AppBar>

      <Drawer anchor="right" open={menuOpen} onClose={() => setMenuOpen(false)}>
        <Box sx={{ width: 270, p: 2 }} role="presentation" onClick={() => setMenuOpen(false)}>
          <Box sx={{ mb: 2, px: 1 }}>
            <BrandLogo size={28} />
          </Box>
          <List>
            {NAV_ITEMS.map((item) => (
              <ListItemButton key={item.to} component={RouterLink} to={item.to} selected={location.pathname === item.to}>
                <ListItemText primary={item.label} />
              </ListItemButton>
            ))}
            <ListItemButton component="a" href={PROJECT_URL} target="_blank" rel="noopener noreferrer">
              <ListItemText primary="GitHub" />
            </ListItemButton>
          </List>
          {state?.accounts_enabled && (
            <>
              <Divider sx={{ my: 1.5 }} />
              <List>
                {state.user ? (
                  <>
                    <ListItemButton component={RouterLink} to="/conta">
                      <ListItemText primary="Minha conta" secondary={state.user.email} />
                    </ListItemButton>
                    <ListItemButton onClick={() => void logout()}>
                      <ListItemText primary="Sair" />
                    </ListItemButton>
                  </>
                ) : (
                  <>
                    <ListItemButton component={RouterLink} to="/entrar">
                      <ListItemText primary="Entrar" />
                    </ListItemButton>
                    <ListItemButton component={RouterLink} to="/cadastro">
                      <ListItemText primary="Criar conta gratuita" />
                    </ListItemButton>
                  </>
                )}
              </List>
            </>
          )}
        </Box>
      </Drawer>

      <Box component="main" sx={{ flexGrow: 1, py: { xs: 2.5, md: 3.5 } }}>
        <Container maxWidth="xl">{children}</Container>
      </Box>

      <Box component="footer" sx={{ borderTop: 1, borderColor: "divider", py: 4, mt: 4 }}>
        <Container maxWidth="xl">
          <Stack
            direction={{ xs: "column", sm: "row" }}
            justifyContent="space-between"
            alignItems={{ xs: "flex-start", sm: "center" }}
            spacing={2}
          >
            <Box>
              <BrandLogo size={26} />
              <Typography variant="body2" color="text.secondary" sx={{ mt: 1, maxWidth: 460 }}>
                Vagas de tecnologia, direto da fonte oficial. Confirme sempre a oportunidade no site da empresa.
              </Typography>
            </Box>
            <Stack direction="row" spacing={2.5} flexWrap="wrap">
              <Button component={RouterLink} to="/privacidade" size="small" sx={{ color: "text.secondary" }}>
                Privacidade e termos
              </Button>
              <Button component="a" href={PROJECT_URL} target="_blank" rel="noopener noreferrer" size="small" sx={{ color: "text.secondary" }}>
                GitHub
              </Button>
            </Stack>
          </Stack>
        </Container>
      </Box>
    </Box>
  );
}
