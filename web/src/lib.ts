import type { ModelProvider } from "./types";

export function fmtDate(value?: string | null): string {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function fmtTimeAgo(value?: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  const diffMs = Date.now() - date.getTime();
  const future = diffMs < 0;
  const seconds = Math.floor(Math.abs(diffMs) / 1000);
  if (seconds < 45) return "just now";
  const minutes = Math.floor(seconds / 60);
  const hours = Math.floor(minutes / 60);
  const days = Math.floor(hours / 24);
  const months = Math.floor(days / 30);
  const years = Math.floor(days / 365);
  let label: string;
  if (minutes < 60) label = `${minutes}m`;
  else if (hours < 24) label = `${hours}h`;
  else if (days < 30) label = `${days}d`;
  else if (months < 12) label = `${months}mo`;
  else label = `${years}y`;
  return future ? `in ${label}` : `${label} ago`;
}

export function fmtNumber(value: number | null | undefined, digits = 1, suffix = ""): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return `${value.toFixed(digits)}${suffix}`;
}

export function fmtDuration(seconds?: number | null): string {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 60) return `${seconds.toFixed(1)}s`;
  if (seconds < 3600) return `${(seconds / 60).toFixed(1)}m`;
  return `${(seconds / 3600).toFixed(1)}h`;
}

export function fmtContext(tokens?: number | null): string {
  if (!tokens) return "—";
  if (tokens >= 1024) return `${Math.round(tokens / 1024)}k`;
  return String(tokens);
}

export function fmtBytes(bytes?: number | null): string {
  if (!bytes) return "—";
  if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(1)} GB`;
  if (bytes >= 1024 ** 2) return `${(bytes / 1024 ** 2).toFixed(0)} MB`;
  return `${bytes} B`;
}

export function statusTone(status: string): "ok" | "warn" | "bad" | "neutral" | "info" {
  switch (status) {
    case "completed":
      return "ok";
    case "queued":
    case "pending":
      return "neutral";
    case "running":
      return "info";
    case "completed_with_errors":
      return "warn";
    case "failed":
      return "bad";
    default:
      return "neutral";
  }
}

export function taskTitle(slug?: string): string {
  if (!slug) return "—";
  return slug.replace(/[-_]/g, "");
}

export function getPath(obj: unknown, path: (string | number)[]): unknown {
  let cur: unknown = obj;
  for (const key of path) {
    if (cur === null || cur === undefined || typeof cur !== "object") return undefined;
    cur = (cur as Record<string | number, unknown>)[key];
  }
  return cur;
}

export function setPath(obj: unknown, path: (string | number)[], value: unknown): unknown {
  if (path.length === 0) return value;
  const [head, ...rest] = path;
  let clone: Record<string | number, unknown> | unknown[];
  if (Array.isArray(obj)) {
    clone = [...obj];
  } else if (obj && typeof obj === "object") {
    clone = { ...(obj as Record<string, unknown>) };
  } else {
    clone = typeof head === "number" ? [] : {};
  }
  const holder = clone as Record<string | number, unknown>;
  holder[head] = setPath(holder[head] as unknown, rest, value);
  return clone;
}

export function slugify(value: string): string {
  const slug = value
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 64)
    .replace(/-+$/g, "");
  return slug || "task";
}

export function autoTaskName(prompt: string): string {
  const line = prompt.split("\n").map((l) => l.trim()).find(Boolean);
  return line ? line.slice(0, 80).trimEnd() : "Untitled task";
}


export interface FamilyTheme {
  key: string;
  bg: string;
  border: string;
  iconBg: string;
  iconText: string;
  accent: string;
}

const FAMILY_PALETTE: Record<string, Omit<FamilyTheme, "key">> = {
  emerald: { bg: "#ecfdf5", border: "#a7f3d0", iconBg: "#d1fae5", iconText: "#047857", accent: "#047857" },
  amber: { bg: "#fffbeb", border: "#fde68a", iconBg: "#fef3c7", iconText: "#b45309", accent: "#b45309" },
  sky: { bg: "#f0f9ff", border: "#bae6fd", iconBg: "#e0f2fe", iconText: "#0369a1", accent: "#0369a1" },
  violet: { bg: "#f5f3ff", border: "#ddd6fe", iconBg: "#ede9fe", iconText: "#6d28d9", accent: "#6d28d9" },
  rose: { bg: "#fff1f2", border: "#fecdd3", iconBg: "#ffe4e6", iconText: "#be123c", accent: "#be123c" },
  teal: { bg: "#f0fdfa", border: "#99f6e4", iconBg: "#ccfbf1", iconText: "#0f766e", accent: "#0f766e" },
  orange: { bg: "#fff7ed", border: "#fed7aa", iconBg: "#ffedd5", iconText: "#c2410c", accent: "#c2410c" },
  indigo: { bg: "#eef2ff", border: "#c7d2fe", iconBg: "#e0e7ff", iconText: "#4338ca", accent: "#4338ca" },
};
const FAMILY_PALETTE_ORDER = ["emerald", "amber", "sky", "violet", "rose", "teal", "orange", "indigo"];
const KNOWN_FAMILY_COLORS: Record<string, string> = {
  qwen4: "emerald",
  "qwen3.8": "sky",
  "muse-glimmer-1.5": "amber",
  "muse-glimmer": "amber",
  nemochonk: "violet",
};
const FAMILY_STOP_TOKENS = new Set([
  "instruct", "it", "chat", "base", "uncensored", "preview", "experimental",
  "nano", "mini", "flash", "next",
]);

export function normalizeFamilyKey(family?: string | null, fallback = "unknown"): string {
  const raw = (family || fallback || "unknown").toLowerCase().trim();
  const parts = raw.split(/[\s_/-]+/).filter(Boolean);
  const cleaned = parts.filter(
    (part) =>
      !/^\d+(?:\.\d+)?b$/.test(part) &&
      !/^a\d+b$/.test(part) &&
      !FAMILY_STOP_TOKENS.has(part),
  );
  return cleaned.join("-") || raw || "unknown";
}

export function familyTheme(family?: string | null, fallback = "unknown"): FamilyTheme {
  const key = normalizeFamilyKey(family, fallback);
  let color = KNOWN_FAMILY_COLORS[key];
  if (!color) {
    if (key.startsWith("qwen4")) color = "emerald";
    else if (key.startsWith("qwen3")) color = "sky";
    else if (key.includes("glimmer")) color = "amber";
    else if (key.includes("nemochonk")) color = "violet";
  }
  if (!color) {
    let hash = 0;
    for (let i = 0; i < key.length; i += 1) {
      hash = (hash * 31 + key.charCodeAt(i)) | 0;
    }
    color = FAMILY_PALETTE_ORDER[Math.abs(hash) % FAMILY_PALETTE_ORDER.length];
  }
  return { key, ...(FAMILY_PALETTE[color] || FAMILY_PALETTE.emerald) };
}

function _parseHex(hex: string): [number, number, number] | null {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) return null;
  const value = parseInt(m[1], 16);
  return [(value >> 16) & 255, (value >> 8) & 255, value & 255];
}

function _mixHex(whiteRatio: number, rgb: [number, number, number]): string {
  const channels = rgb.map((c) => Math.round(255 * whiteRatio + c * (1 - whiteRatio)));
  return `#${channels.map((c) => c.toString(16).padStart(2, "0")).join("")}`;
}

export function themeFromColor(color: string | null | undefined, key: string): FamilyTheme {
  const rgb = color ? _parseHex(color) : null;
  if (!rgb) return familyTheme(key, key);
  return {
    key,
    bg: _mixHex(0.90, rgb),
    border: _mixHex(0.72, rgb),
    iconBg: _mixHex(0.82, rgb),
    iconText: color as string,
    accent: color as string,
  };
}

export function resolveProviderFromCatalog(
  family: string | null | undefined,
  fallback: string | null | undefined,
  providers: ModelProvider[] | undefined,
): ModelProvider | null {
  if (!providers?.length) return null;
  const text = `${family || ""} ${fallback || ""}`.toLowerCase();
  const tokens = text.split(/[^a-z0-9]+/).filter(Boolean);
  for (const provider of providers) {
    for (const alias of provider.aliases) {
      const a = alias.toLowerCase();
      if (a.length <= 2) {
        if (tokens.includes(a)) return provider;
      } else if (tokens.some((t) => t === a || t.startsWith(a))) {
        return provider;
      }
    }
  }
  return null;
}

export function latestMeasurementByKind<T extends { kind: string; id: number }>(
  measurements: T[],
  kind: string,
): T | null {
  return measurements
    .filter((m) => m.kind === kind)
    .sort((a, b) => b.id - a.id)[0] || null;
}
