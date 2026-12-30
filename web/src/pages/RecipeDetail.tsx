import { useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Copy, Pencil, Trash2, X } from "lucide-react";
import { deleteRecipe, getRecipe, updateRecipe } from "../api";
import { Card, ErrorBox, PageHeader, Pill, Spinner, StatusBadge } from "../components/ui";
import ModelFamilyIcon from "../components/ModelFamilyIcon";
import {
  familyTheme,
  fmtContext,
  fmtDate,
  fmtDuration,
  fmtNumber,
  latestMeasurementByKind,
  themeFromColor,
} from "../lib";

function InfoTip({ label, children }: { label: string; children: ReactNode }) {
  return (
    <span className="group relative inline-flex cursor-help border-b border-dotted border-stone-400">
      {label}
      <span
        role="tooltip"
        className="pointer-events-none absolute left-0 top-full z-30 mt-1 hidden w-72 rounded-lg border border-stone-200 bg-white p-2.5 text-[11px] font-normal normal-case leading-relaxed tracking-normal text-stone-600 shadow-lg group-hover:block"
      >
        {children}
      </span>
    </span>
  );
}

export default function RecipeDetail() {
  const { id } = useParams();
  const recipeId = Number(id);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: ["recipe", recipeId], queryFn: () => getRecipe(recipeId) });
  const [editOpen, setEditOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [nameDraft, setNameDraft] = useState("");
  const [descriptionDraft, setDescriptionDraft] = useState("");

  const editMutation = useMutation({
    mutationFn: () => updateRecipe(recipeId, { name: nameDraft, description: descriptionDraft }),
    onSuccess: () => {
      setEditOpen(false);
      void queryClient.invalidateQueries();
    },
  });
  const deleteMutation = useMutation({
    mutationFn: () => deleteRecipe(recipeId),
    onSuccess: () => {
      void queryClient.invalidateQueries();
      navigate("/recipes");
    },
  });

  if (query.isLoading) return <Spinner label="Loading recipe…" />;
  if (query.isError) return <ErrorBox error={query.error} />;
  const { recipe, measurements, runs } = query.data!;
  const maxCtxM = latestMeasurementByKind(measurements, "max_context");
  const profileM = latestMeasurementByKind(measurements, "profile");
  const hasMeasurements = Boolean(maxCtxM || profileM);
  const model = recipe.model;
  const provider = model?.provider || null;
  const theme = provider ? themeFromColor(provider.color, provider.id) : familyTheme(model?.family, recipe.name);

  return (
    <div>
      <PageHeader
        title={<span className="flex items-center gap-3">{recipe.name}</span>}
        subtitle={<span><Pill tone={recipe.engine === "basalt" ? "info" : "neutral"}>{recipe.engine}</Pill> {recipe.description && <span className="ml-2">{recipe.description}</span>}</span>}
        actions={
          <>
            <Link to="/recipes" className="inline-flex items-center gap-1.5 rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"><ArrowLeft size={15} /> Recipes</Link>
            <Link to={`/recipes/new?from=${recipe.id}`} title="Copy this recipe into a new recipe with a new name" className="inline-flex items-center gap-1.5 rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"><Copy size={15} /> Copy recipe</Link>
            <button
              type="button"
              onClick={() => {
                setNameDraft(recipe.name);
                setDescriptionDraft(recipe.description);
                editMutation.reset();
                setEditOpen(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"
            >
              <Pencil size={15} /> Edit name / description
            </button>
            <button
              type="button"
              onClick={() => { deleteMutation.reset(); setDeleteOpen(true); }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 bg-white px-3 py-2 text-sm font-medium text-rose-700 hover:bg-rose-50"
            >
              <Trash2 size={15} /> Delete recipe
            </button>
          </>
        }
      />

      <div className="grid gap-4 lg:grid-cols-[1fr_1.15fr]">
        <Card className="p-5" style={{ backgroundColor: theme.bg, borderColor: theme.border }}>
          <div className="flex items-start gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg" style={{ backgroundColor: theme.iconBg, color: theme.iconText }}>
              <ModelFamilyIcon provider={provider} family={model?.family} fallback={recipe.name} />
            </span>
            <div>
              <div className="text-sm font-semibold">Model</div>
              <div className="mt-0.5 text-lg font-semibold">{model?.family || "—"}</div>
              {provider && <div className="mt-0.5 text-xs text-stone-600">Provider: {provider.name}</div>}
            </div>
          </div>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {model?.format && <Pill>{model.format}</Pill>}
            {model?.quant && <Pill>{model.quant}</Pill>}
            {model?.bpw !== null && model?.bpw !== undefined && <Pill>{fmtNumber(model.bpw, 2)} bpw</Pill>}
          </div>
          <div className="mt-3 text-[11px] text-stone-600">
            <InfoTip label="Reasoning effort: max (auto-mapped)">
              All recipes request max reasoning effort. Each engine maps max to the highest supported tier for the loaded model: for example, Basalt Qwen4 uses xhigh, models supporting max use max, and llama.cpp passes reasoning_effort through chat template kwargs.
            </InfoTip>
          </div>
          <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
            <div><dt className="text-stone-600">Params total / active</dt><dd>{model?.params_total_b ?? "—"}B / {model?.params_active_b ?? "—"}B</dd></div>
            <div><dt className="text-stone-600">File size</dt><dd>{model?.file_size_bytes ? `${fmtNumber(model.file_size_bytes / 1024 ** 3, 2)} GB` : "—"}</dd></div>
            <div><dt className="text-stone-600">Max context</dt><dd>{fmtContext(recipe.max_context)}</dd></div>
            <div className="col-span-2"><dt className="text-stone-600">File path</dt><dd className="mono break-all">{model?.file_path || "—"}</dd></div>
            <div className="col-span-2"><dt className="text-stone-600">Source</dt><dd className="break-all">{model?.source_url || "—"}{model?.source_revision ? ` @ ${model.source_revision}` : ""}</dd></div>
          </dl>
          {model?.notes && <p className="mt-3 text-xs text-stone-600">{model.notes}</p>}
        </Card>
        <Card className="overflow-hidden">
          <div className="border-b border-stone-200 px-4 py-3 text-sm font-semibold">Runtime payload</div>
          <pre className="mono max-h-[380px] overflow-auto p-4 text-[11px] leading-relaxed text-stone-700">{JSON.stringify(recipe.payload, null, 2)}</pre>
        </Card>
      </div>

      <h2 className="mb-2 mt-6 text-base font-semibold">Measurements <span className="text-xs font-normal text-stone-500">(captured automatically before the first run)</span></h2>
      {!hasMeasurements ? (
        <Card className="p-4 text-sm text-stone-500">No measurements yet. Profile and max-context measurements are captured automatically before the first run.</Card>
      ) : (
        <Card className="p-5">
          <dl className="grid grid-cols-2 gap-x-4 gap-y-4 text-sm sm:grid-cols-3 lg:grid-cols-5">
            <div>
              <dt className="text-xs text-stone-500">
                <InfoTip label="Peak VRAM">
                  From the latest max-context probe: VRAM after loading the model at its configured context. Baseline VRAM before load: {maxCtxM?.baseline_vram_mb != null ? `${fmtNumber(maxCtxM.baseline_vram_mb, 0)} MB` : "—"}.
                </InfoTip>
              </dt>
              <dd className="mt-0.5 font-medium">{maxCtxM?.peak_vram_mb != null ? `${fmtNumber(maxCtxM.peak_vram_mb, 0)} MB` : "—"}</dd>
            </div>
            <div>
              <dt className="text-xs text-stone-500">
                <InfoTip label="Host RAM">
                  Host RAM is computed as <code className="rounded bg-stone-100 px-1">MemTotal − MemAvailable</code> from atlas status. It is sampled once after model load for the max-context measurement (and again after profile probes for the profile measurement, keeping the larger snapshot). It is not a continuous peak; reclaimable page cache counts as available.
                </InfoTip>
              </dt>
              <dd className="mt-0.5 font-medium">{maxCtxM?.host_ram_peak_mb != null ? `${fmtNumber(maxCtxM.host_ram_peak_mb, 0)} MB` : "—"}</dd>
            </div>
            <div>
              <dt className="text-xs text-stone-500">Load time</dt>
              <dd className="mt-0.5 font-medium">{fmtDuration(maxCtxM?.load_time_s)}</dd>
            </div>
            <div>
              <dt className="text-xs text-stone-500">
                <InfoTip label="Decode">
                  Profile decode probe: fixed ARC-AGI-2 puzzle (e8686506), capped at 10,000 output tokens. Decode tok/s uses whatever the model actually generated (up to the cap) over its decode time; the tokens used are shown below.
                </InfoTip>
              </dt>
              <dd className="mt-0.5 font-medium">{profileM?.decode_tps != null ? `${fmtNumber(profileM.decode_tps, 1)} t/s` : "—"}</dd>
              {profileM?.decode_tokens != null && (
                <dd className="text-[11px] text-stone-500">
                  {fmtNumber(profileM.decode_tokens, 0)} / {fmtNumber(profileM.max_decode_tokens ?? 10000, 0)} tokens
                </dd>
              )}
            </div>
            <div>
              <dt className="text-xs text-stone-500">
                <InfoTip label="Prefill">
                  Profile prefill probe: random-character prompt with a 1-token output cap so prompt-cache reuse does not affect prefill. Prefill tok/s uses prompt processing time for the prompt tokens shown below.
                </InfoTip>
              </dt>
              <dd className="mt-0.5 font-medium">{profileM?.prefill_tps != null ? `${fmtNumber(profileM.prefill_tps, 1)} t/s` : "—"}</dd>
              {profileM?.prefill_tokens != null && (
                <dd className="text-[11px] text-stone-500">{fmtNumber(profileM.prefill_tokens, 0)} prompt tokens</dd>
              )}
            </div>
          </dl>
          <div className="mt-4 flex flex-wrap gap-x-4 gap-y-1 border-t border-stone-100 pt-3 text-[11px] text-stone-500">
            <span>Max-context probe: {fmtDate(maxCtxM?.created_at)}</span>
            <span>Profile probe: {fmtDate(profileM?.created_at)}</span>
          </div>
        </Card>
      )}

      <h2 className="mb-2 mt-6 text-base font-semibold">Runs</h2>
      {runs.length === 0 ? <Card className="p-4 text-sm text-stone-500">No runs for this recipe yet.</Card> : (
        <Card className="overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-stone-50 text-left text-[11px] uppercase tracking-wide text-stone-500"><tr><th className="px-4 py-2">Run</th><th className="px-4 py-2">Suite</th><th className="px-4 py-2">Trials</th><th className="px-4 py-2">Status</th><th className="px-4 py-2">Created</th></tr></thead>
            <tbody className="divide-y divide-stone-100">
              {runs.map((run) => (
                <tr key={run.id}>
                  <td className="px-4 py-2"><Link className="font-medium text-emerald-800" to={`/runs/${run.id}`}>#{run.id}</Link></td>
                  <td className="px-4 py-2">{run.suite?.label}</td>
                  <td className="px-4 py-2">{run.trials_per_task}×</td>
                  <td className="px-4 py-2"><StatusBadge status={run.status} /></td>
                  <td className="px-4 py-2 text-xs text-stone-500">{fmtDate(run.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      {editOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/40 p-4" onClick={() => setEditOpen(false)}>
          <div className="w-full max-w-lg rounded-xl bg-white p-5 shadow-xl" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between">
              <div className="text-base font-semibold">Edit recipe</div>
              <button type="button" onClick={() => setEditOpen(false)} className="rounded p-1 text-stone-400 hover:bg-stone-100 hover:text-stone-700"><X size={16} /></button>
            </div>
            <div className="mt-1 text-xs text-stone-500">Only name and description are editable. Copy the recipe to change its model or engine settings.</div>
            <form
              className="mt-4 grid gap-3"
              onSubmit={(e) => {
                e.preventDefault();
                editMutation.mutate();
              }}
            >
              <label className="grid gap-1 text-xs font-medium text-stone-700">Name
                <input value={nameDraft} onChange={(e) => setNameDraft(e.target.value)} required className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm font-normal" />
              </label>
              <label className="grid gap-1 text-xs font-medium text-stone-700">Description
                <textarea value={descriptionDraft} onChange={(e) => setDescriptionDraft(e.target.value)} rows={4} className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm font-normal" />
              </label>
              {editMutation.isError && <ErrorBox error={editMutation.error} />}
              <div className="flex justify-end gap-2">
                <button type="button" onClick={() => setEditOpen(false)} className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm text-stone-600">Cancel</button>
                <button type="submit" disabled={editMutation.isPending || !nameDraft.trim()} className="rounded-lg bg-stone-900 px-3 py-2 text-sm font-medium text-white disabled:opacity-50">{editMutation.isPending ? "Saving…" : "Save"}</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {deleteOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/40 p-4" onClick={() => setDeleteOpen(false)}>
          <div className="w-full max-w-lg rounded-xl bg-white p-5 shadow-xl" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between">
              <div className="text-base font-semibold text-rose-700">Delete recipe?</div>
              <button type="button" onClick={() => setDeleteOpen(false)} className="rounded p-1 text-stone-400 hover:bg-stone-100 hover:text-stone-700"><X size={16} /></button>
            </div>
            <p className="mt-3 text-sm text-stone-600">
              This permanently deletes <span className="font-medium text-stone-800">{recipe.name}</span>, its measurements, and <span className="font-medium text-stone-800">{runs.length}{runs.length >= 30 ? "+" : ""} run(s)</span> including all trials, submissions, ratings, logs and generated files.
            </p>
            {runs.some((r) => r.status === "queued" || r.status === "running") && (
              <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">This recipe has an active run. Wait until it finishes before deleting.</div>
            )}
            {deleteMutation.isError && <div className="mt-3"><ErrorBox error={deleteMutation.error} /></div>}
            <div className="mt-4 flex justify-end gap-2">
              <button type="button" onClick={() => setDeleteOpen(false)} className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm text-stone-600">Cancel</button>
              <button
                type="button"
                disabled={deleteMutation.isPending || runs.some((r) => r.status === "queued" || r.status === "running")}
                onClick={() => deleteMutation.mutate()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-rose-700 px-3 py-2 text-sm font-medium text-white hover:bg-rose-800 disabled:opacity-50"
              >
                <Trash2 size={14} /> {deleteMutation.isPending ? "Deleting…" : "Delete recipe and runs"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
