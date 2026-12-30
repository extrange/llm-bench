import type { ModelProvider } from "../types";

function monogram(family?: string | null, fallback = "unknown"): string {
  const raw = (family || fallback || "model").replace(/[^a-zA-Z0-9\s._-]/g, " ");
  const words = raw
    .split(/[\s._-]+/)
    .filter((word) => word && !/^\d+(?:\.\d+)?$/.test(word) && !/^\d+b$/i.test(word) && !/^a\d+b$/i.test(word));
  if (words.length >= 2) return `${words[0][0]}${words[1][0]}`.toUpperCase();
  const word = words[0] || raw || "M";
  return word.slice(0, 2).toUpperCase();
}

export default function ModelFamilyIcon({
  family,
  fallback,
  provider,
}: {
  family?: string | null;
  fallback?: string;
  provider?: ModelProvider | null;
}) {
  const label = provider?.name || family || fallback || "model family";
  if (provider?.logo_url) {
    return (
      <span title={provider.name} className="inline-flex items-center justify-center">
        <img src={provider.logo_url} alt={provider.name} className="h-5 w-5 object-contain" />
      </span>
    );
  }
  return (
    <span
      title={label}
      aria-label={`${label} monogram`}
      className="inline-flex h-[18px] w-[18px] items-center justify-center text-[10px] font-bold leading-none tracking-tight"
    >
      {monogram(family, fallback)}
    </span>
  );
}
