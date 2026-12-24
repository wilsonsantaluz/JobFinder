import { useCallback, useEffect, useState } from "react";
import {
  Alert,
  AppBar,
  Box,
  Button,
  Chip,
  Drawer,
  IconButton,
  List,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Skeleton,
  Stack,
  Toolbar,
  Tooltip,
  Typography,
} from "@mui/material";
import AutoAwesomeIcon from "@mui/icons-material/AutoAwesome";
import BusinessIcon from "@mui/icons-material/Business";
import DarkModeOutlinedIcon from "@mui/icons-material/DarkModeOutlined";
import DashboardOutlinedIcon from "@mui/icons-material/DashboardOutlined";
import LightModeOutlinedIcon from "@mui/icons-material/LightModeOutlined";
import LinkIcon from "@mui/icons-material/Link";
import MenuIcon from "@mui/icons-material/Menu";
import QueueIcon from "@mui/icons-material/Queue";
import RefreshIcon from "@mui/icons-material/Refresh";
import StorageIcon from "@mui/icons-material/Storage";
import WorkOutlineIcon from "@mui/icons-material/WorkOutline";
import { apiRequest } from "../../api/client";
import type { DashboardOverviewResponse } from "../../api/types";
import { BrandLogo } from "../../components/BrandLogo";
import { useThemeMode } from "../../theme/ThemeModeContext";
import { AiSection } from "./AiSection";
import { OverviewSection } from "./OverviewSection";
import { ResourceTable, type ResourceKey } from "./ResourceTable";

type ViewKey = "overview" | "ai" | ResourceKey;

const DRAWER_WIDTH = 248;

const NAV_ITEMS: { key: ViewKey; label: string; icon: typeof DashboardOutlinedIcon }[] = [
  { key: "overview", label: "Visão geral", icon: DashboardOutlinedIcon },
  { key: "ai", label: "IA e crescimento", icon: AutoAwesomeIcon },
  { key: "companies", label: "Empresas", icon: BusinessIcon },
  { key: "careers", label: "Carreiras", icon: LinkIcon },
  { key: "jobs", label: "Vagas observadas", icon: WorkOutlineIcon },
  { key: "boards", label: "Boards ATS", icon: StorageIcon },
  { key: "queue", label: "Fila", icon: QueueIcon },
];

export function DashboardApp() {
  const { mode, toggleMode } = useThemeMode();
  const [view, setView] = useState<ViewKey>("overview");
  const [mobileOpen, setMobileOpen] = useState(false);
  const [overview, setOverview] = useState<DashboardOverviewResponse | null>(null);
  const [error, setError] = useState("");
  const [refreshTick, setRefreshTick] = useState(0);

  const loadOverview = useCallback(async () => {
    setError("");
    try {
      const data = await apiRequest<DashboardOverviewResponse>("/api/v1/dashboard/overview");
      setOverview(data);
    } catch {
      setError("Não foi possível carregar as métricas do banco de catálogo.");
    }
  }, []);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview, refreshTick]);

  const activeLabel = NAV_ITEMS.find((n) => n.key === view)?.label || "Visão geral";

  const drawerContent = (
    <Box sx={{ display: "flex", flexDirection: "column", height: "100%", p: 2 }}>
      <Box sx={{ px: 1, pb: 2 }}>
        <BrandLogo size={30} />
        <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 0.75, fontWeight: 600 }}>
          PAINEL DE OPERAÇÃO
        </Typography>
      </Box>
      <List sx={{ flexGrow: 1 }}>
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <ListItemButton
              key={item.key}
              selected={view === item.key}
              onClick={() => {
                setView(item.key);
                setMobileOpen(false);
              }}
              sx={{ borderRadius: 2, mb: 0.5 }}
            >
              <ListItemIcon sx={{ minWidth: 36 }}>
                <Icon fontSize="small" color={view === item.key ? "primary" : "inherit"} />
              </ListItemIcon>
              <ListItemText primary={item.label} primaryTypographyProps={{ fontWeight: view === item.key ? 700 : 500, fontSize: "0.9rem" }} />
            </ListItemButton>
          );
        })}
      </List>
      <Chip size="small" variant="outlined" color="success" label="Somente leitura" sx={{ alignSelf: "flex-start" }} />
    </Box>
  );

  return (
    <Box sx={{ display: "flex", minHeight: "100vh" }}>
      <Box component="nav" sx={{ width: { md: DRAWER_WIDTH }, flexShrink: { md: 0 } }}>
        <Drawer
          variant="temporary"
          open={mobileOpen}
          onClose={() => setMobileOpen(false)}
          sx={{ display: { xs: "block", md: "none" }, "& .MuiDrawer-paper": { width: DRAWER_WIDTH } }}
        >
          {drawerContent}
        </Drawer>
        <Drawer
          variant="permanent"
          open
          sx={{
            display: { xs: "none", md: "block" },
            "& .MuiDrawer-paper": { width: DRAWER_WIDTH, borderRight: 1, borderColor: "divider" },
          }}
        >
          {drawerContent}
        </Drawer>
      </Box>

      <Box sx={{ flexGrow: 1, minWidth: 0, display: "flex", flexDirection: "column" }}>
        <AppBar position="sticky">
          <Toolbar sx={{ gap: 1.5 }}>
            <IconButton
              color="inherit"
              onClick={() => setMobileOpen(true)}
              aria-label="Abrir navegação"
              sx={{ display: { md: "none" } }}
            >
              <MenuIcon />
            </IconButton>
            <Box sx={{ flexGrow: 1 }}>
              <Typography variant="h6" sx={{ lineHeight: 1.1 }}>
                {activeLabel}
              </Typography>
            </Box>
            <Tooltip title={mode === "light" ? "Tema escuro" : "Tema claro"}>
              <IconButton onClick={toggleMode} color="inherit" aria-label="Alternar tema">
                {mode === "light" ? <DarkModeOutlinedIcon fontSize="small" /> : <LightModeOutlinedIcon fontSize="small" />}
              </IconButton>
            </Tooltip>
            <Button variant="outlined" size="small" startIcon={<RefreshIcon />} onClick={() => setRefreshTick((n) => n + 1)}>
              Atualizar
            </Button>
          </Toolbar>
        </AppBar>

        <Box component="main" sx={{ p: { xs: 2, md: 3 }, flexGrow: 1 }}>
          <Stack spacing={2.5}>
            {error && <Alert severity="error">{error}</Alert>}
            {view === "overview" ? (
              overview ? <OverviewSection data={overview} /> : <Skeleton variant="rounded" height={320} />
            ) : view === "ai" ? (
              <AiSection refreshTick={refreshTick} />
            ) : (
              <ResourceTable resource={view} labels={overview?.labels || {}} refreshTick={refreshTick} />
            )}
          </Stack>
        </Box>
      </Box>
    </Box>
  );
}
