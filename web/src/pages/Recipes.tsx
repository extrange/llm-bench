import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { getRecipes } from "../api";
import { Card, ErrorBox, PageHeader, Pill, Spinner } from "../components/ui";
import ModelFamilyIcon from "../components/ModelFamilyIcon";
import { familyTheme, fmtContext, fmtNumber, themeFromColor } from "../lib";

export default function Recipes() {
  const query = useQuery({ queryKey: ["recipes"], queryFn: getRecipes });
  const [q, setQ] = useState("");
  const [engine, setEngine] = useState("");
  const recipes = useMemo(() => {
    const rows = query.data?.recipes || [];
    return rows.filter((r) => {
      if (engine && r.engine !== engine) return false;
      if (!q) return true;
      const hay = `${r.name} ${r.engine} ${r.model?.family || ""} ${r.model?.quant || ""} ${r.model?.format || ""} ${r.description}`.toLowerCase();
      return hay.includes(q.toLowerCase());
    });
  }, [query.data, q, engine]);

  return (
    <div>
      <PageHeader
        title="Recipes"
        subtitle="Immutable serving configurations: model + engine + runtime parameters. Copy a recipe to change anything except name/description."
        actions={
          <Link to="/recipes/new" className="inline-flex items-center gap-1.5 rounded-lg bg-stone-900 px-3 py-2 text-sm font-medium text-white hover:bg-stone-800">
            <Plus size={15} /> New recipe
          </Link>
        }
      />
      <div className="mb-4 flex flex-wrap gap-2">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search recipes, quants, families…" className="w-72 rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm" />
        <select value={engine} onChange={(e) => setEngine(e.target.value)} className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm">
          <option value="">All engines</option>
          <option value="basalt">Basalt</option>
          <option value="llama_cpp">llama.cpp</option>
        </select>
      </div>
      {query.isLoading ? <Spinner /> : query.isError ? <ErrorBox error={query.error} /> : (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {recipes.map((r) => {
            const maxM = r.measurements?.max_context;
            const profile = r.measurements?.profile;
            const model = r.model;
            const provider = model?.provider || null;
            const theme = provider ? themeFromColor(provider.color, provider.id) : familyTheme(model?.family, r.name);
            const showFamily = Boolean(model?.family && model.family.toLowerCase() !== r.name.toLowerCase());
            const extraMeta = [
              model?.format,
              model?.bpw !== null && model?.bpw !== undefined ? `${fmtNumber(model.bpw, 2)} bpw` : null,
            ].filter(Boolean).join(" · ");
            return (
              <Link key={r.id} to={`/recipes/${r.id}`} className="group">
                <Card
                  className="h-full p-4 transition group-hover:shadow-md"
                  style={{ backgroundColor: theme.bg, borderColor: theme.border }}
                >
                  <div className="flex items-start gap-2.5">
                    <span
                      className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg"
                      style={{ backgroundColor: theme.iconBg, color: theme.iconText }}
                    >
                      <ModelFamilyIcon provider={provider} family={model?.family} fallback={r.name} />
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="truncate font-semibold leading-tight text-stone-900" title={r.name}>{r.name}</div>
                      <div className="mt-0.5 text-xs text-stone-600">{r.engine}</div>
                    </div>
                  </div>

                  {showFamily && (
                    <div className="mt-3 truncate text-sm font-medium text-stone-800" title={model.family}>{model.family}</div>
                  )}

                  <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px]" title={extraMeta || undefined}>
                    {model?.quant && <Pill>{model.quant}</Pill>}
                    {r.max_context && <Pill>{fmtContext(r.max_context)} ctx</Pill>}
                  </div>

                  <div className="mt-3 grid grid-cols-3 gap-2 border-t pt-3 text-xs" style={{ borderColor: theme.border }}>
                    <div>
                      <span className="text-stone-600">Peak VRAM</span>
                      <div className="font-medium">{maxM?.peak_vram_mb ? `${fmtNumber(maxM.peak_vram_mb, 0)} MB` : "—"}</div>
                    </div>
                    <div title={profile?.decode_tokens != null ? `${fmtNumber(profile.decode_tokens, 0)} generated tokens (cap ${fmtNumber(profile.max_decode_tokens ?? 10000, 0)})` : undefined}>
                      <span className="text-stone-600">Decode</span>
                      <div className="font-medium">{profile?.decode_tps != null ? `${fmtNumber(profile.decode_tps, 1)} t/s` : "—"}</div>
                    </div>
                    <div title={profile?.prefill_tokens != null ? `${fmtNumber(profile.prefill_tokens, 0)} prompt tokens` : undefined}>
                      <span className="text-stone-600">Prefill</span>
                      <div className="font-medium">{profile?.prefill_tps != null ? `${fmtNumber(profile.prefill_tps, 1)} t/s` : "—"}</div>
                    </div>
                  </div>

                  {r.description && <div className="mt-2 line-clamp-1 text-xs text-stone-600" title={r.description}>{r.description}</div>}
                </Card>
              </Link>
            );
          })}
          {recipes.length === 0 && <div className="col-span-full rounded-xl border border-dashed border-stone-300 p-8 text-center text-sm text-stone-500">No recipes match.</div>}
        </div>
      )}
    </div>
  );
}
