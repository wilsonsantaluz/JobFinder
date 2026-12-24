import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { ThemeModeProvider } from "./theme/ThemeModeContext";
import { DashboardApp } from "./features/dashboard/DashboardApp";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ThemeModeProvider>
      <DashboardApp />
    </ThemeModeProvider>
  </StrictMode>,
);
