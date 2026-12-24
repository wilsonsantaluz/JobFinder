import { useEffect, useRef } from "react";
import { Box } from "@mui/material";

declare global {
  interface Window {
    turnstile?: {
      render: (container: HTMLElement, options: { sitekey: string; callback: (token: string) => void; "expired-callback"?: () => void }) => string;
      remove?: (widgetId: string) => void;
    };
  }
}

export function TurnstileField({ sitekey, onToken }: { sitekey: string; onToken: (token: string) => void }) {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!sitekey) return;
    let widgetId: string | null = null;
    const renderWidget = () => {
      if (containerRef.current && window.turnstile && !widgetId) {
        widgetId = window.turnstile.render(containerRef.current, {
          sitekey,
          callback: (token) => onToken(token),
          "expired-callback": () => onToken(""),
        });
      }
    };
    const existing = document.querySelector('script[src*="challenges.cloudflare.com/turnstile"]');
    if (window.turnstile) {
      renderWidget();
    } else if (existing) {
      existing.addEventListener("load", renderWidget);
    } else {
      const script = document.createElement("script");
      script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
      script.async = true;
      script.defer = true;
      script.addEventListener("load", renderWidget);
      document.head.appendChild(script);
    }
    return () => {
      if (widgetId && window.turnstile?.remove) {
        window.turnstile.remove(widgetId);
      }
    };
  }, [sitekey, onToken]);

  if (!sitekey) return null;
  return <Box ref={containerRef} sx={{ my: 1 }} />;
}
