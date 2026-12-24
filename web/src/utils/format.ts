export const PROJECT_URL = "https://github.com/wilsonsantaluz/JobFinder";

export function ago(ts: number | null | undefined, nowSec?: number): string {
  if (!ts) return "—";
  const now = nowSec ?? Date.now() / 1000;
  const delta = Math.max(0, now - ts);
  if (delta < 90) return "agora há pouco";
  for (const [unit, size] of [
    ["dia", 86400],
    ["h", 3600],
    ["min", 60],
  ] as const) {
    if (delta >= size) {
      const n = Math.floor(delta / size);
      return `há ${n} ${unit}${unit === "dia" && n > 1 ? "s" : ""}`;
    }
  }
  return "agora";
}

export function formatDay(ts: number | null | undefined): string {
  if (!ts) return "—";
  return new Date(ts * 1000).toLocaleDateString("pt-BR", { timeZone: "UTC" });
}

export function formatDateTime(value: unknown): string {
  if (!value) return "—";
  const d =
    typeof value === "number"
      ? new Date(value * 1000)
      : new Date(String(value));
  if (Number.isNaN(d.getTime())) return String(value);
  return `${d.toLocaleDateString("pt-BR", { timeZone: "UTC" })} ${d.toLocaleTimeString("pt-BR", {
    timeZone: "UTC",
    hour: "2-digit",
    minute: "2-digit",
  })} UTC`;
}

export function formatPlace(item: { city?: string; uf?: string; location?: string }): string {
  if (item.city) return item.uf ? `${item.city} – ${item.uf}` : item.city;
  return item.location || "Local não informado";
}

export function safeExternalUrl(value: unknown): string | null {
  try {
    const u = new URL(String(value));
    if ((u.protocol === "https:" || u.protocol === "http:") && !u.username && !u.password) {
      return u.toString();
    }
  } catch {
    // invalid url
  }
  return null;
}

export function companyInitials(name: string): string {
  const words = name.split(/\s+/).filter((w) => w && /[\p{L}\p{N}]/u.test(w[0]));
  return (
    words
      .slice(0, 2)
      .map((w) => w[0])
      .join("")
      .toUpperCase() || "J"
  );
}
