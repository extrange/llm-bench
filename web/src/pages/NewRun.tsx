import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createRun, getRecipes, getRunPreview, getSuites } from "../api";
import { Card, ErrorBox, PageHeader, Pill, Spinner } from "../components/ui";

export default function NewRun() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const recipes = useQuery({ queryKey: ["recipes"], queryFn: getRecipes });
  const suites = useQuery({ queryKey: ["suites"], queryFn: getSuites });
  const [recipeId, setRecipeId] = useState("");
  const [suiteId, setSuiteId] = useState("");
  const [trials, setTrials] = useState(3);
  const [harness, setHarness] = useState("harbor-pi-v1");
  const [reuseExisting, setReuseExisting] = useState(true);

  const currentSuite = suites.data?.suites.find((s) => s.is_current) ?? suites.data?.suites[0];
  const selectedRecipeId = recipeId ? Number(recipeId) : recipes.data?.recipes[0]?.id;
  const selectedSuiteId = suiteId ? Number(suiteId) : currentSuite?.id;
  const selectedSuite = suites.data?.suites.find((s) => s.id === selectedSuiteId);
  const preview = useQuery({
    queryKey: ["run-preview", selectedRecipeId, selectedSuiteId, trials, reuseExisting],
    queryFn: () =>
      getRunPreview({
        recipe_id: selectedRecipeId!,
        suite_id: selectedSuiteId,
        trials_per_task: trials,
        reuse_existing: reuseExisting,
      }),
    enabled: Boolean(selectedRecipeId && selectedSuiteId && trials >= 1),
  });

  const mutation = useMutation({
    mutationFn: createRun,
    onSuccess: (run) => {
      void queryClient.invalidateQueries();
      navigate(`/runs/${run.id}`);
    },
  });

  const ready = recipes.data && suites.data;
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedRecipeId || !selectedSuiteId) return;
    mutation.mutate({
      recipe_id: selectedRecipeId,
      suite_id: selectedSuiteId,
      trials_per_task: trials,
      harness_version: harness,
      settings: {},
      reuse_existing: reuseExisting,
    });
  };

  if (recipes.isLoading || suites.isLoading) return <Spinner />;
  const taskBreakdown = selectedSuite
    ? Object.entries(selectedSuite.task_types).map(([kind, n]) => `${n} ${kind}`).join(" + ")
    : "";
  const previewData = preview.data;
  return (
    <div className="max-w-3xl">
      <PageHeader title="New run" subtitle="Queue a benchmark of one recipe against a suite version. Completed trials for the same recipe and task revision are reused by default; only missing trials execute." />
      <Card className="min-w-0 p-5">
        {!ready ? <ErrorBox error={recipes.error || suites.error} /> : !currentSuite ? (
          <div className="text-sm text-amber-700">No benchmark suite version is available.</div>
        ) : (
          <form onSubmit={submit} className="grid min-w-0 gap-4">
            <div className="grid min-w-0 gap-4 sm:grid-cols-2">
              <label className="grid min-w-0 gap-1 text-sm font-medium">
                Recipe
                <select value={selectedRecipeId ?? ""} onChange={(e) => setRecipeId(e.target.value)} className="w-full min-w-0 rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm font-normal">
                  {recipes.data!.recipes.map((r) => (
                    <option key={r.id} value={r.id}>{r.name} · {r.engine} · {r.model?.quant || "no quant"}</option>
                  ))}
                </select>
              </label>
              <label className="grid min-w-0 gap-1 text-sm font-medium">
                Benchmark suite version
                <select value={selectedSuiteId ?? ""} onChange={(e) => setSuiteId(e.target.value)} className="w-full min-w-0 rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm font-normal">
                  {suites.data!.suites.map((s) => (
                    <option key={s.id} value={s.id}>{s.label}{s.is_current ? " (current)" : ""} · {s.task_count} task(s)</option>
                  ))}
                </select>
                {selectedSuite && (
                  <span className="text-xs font-normal text-stone-500">
                    <span className="block">{selectedSuite.task_count} task(s){taskBreakdown ? ` (${taskBreakdown})` : ""} · Results are compared within this version.</span>
                  </span>
                )}
              </label>
            </div>
            <div className="grid min-w-0 gap-4 sm:grid-cols-2">
              <label className="grid min-w-0 gap-1 text-sm font-medium">
                Trials per task
                <input type="number" min={1} max={20} value={trials} onChange={(e) => setTrials(Number(e.target.value))} className="w-full min-w-0 rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm font-normal" />
              </label>
              <label className="grid min-w-0 gap-1 text-sm font-medium">
                Harness version
                <input value={harness} onChange={(e) => setHarness(e.target.value)} className="w-full min-w-0 rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm font-normal" />
              </label>
            </div>
            <label className="flex min-w-0 items-start gap-2 rounded-lg border border-stone-200 bg-stone-50/70 px-3 py-2.5">
              <input type="checkbox" checked={reuseExisting} onChange={(e) => setReuseExisting(e.target.checked)} className="mt-0.5 h-4 w-4 rounded border-stone-300" />
              <span className="text-sm">
                <span className="font-medium text-stone-800">Reuse completed trials when available</span>
                <span className="block text-xs text-stone-500">Matches the same recipe and task revision across all suite versions. Missing trial attempts are executed; if unchecked, every task runs fresh and new attempts are added to the shared evidence pool.</span>
              </span>
            </label>

            {preview.isLoading && <div className="text-xs text-stone-500">Computing reuse plan…</div>}
            {preview.isError && <ErrorBox error={preview.error} />}
            {previewData && (
              <div className="min-w-0 rounded-lg border border-stone-200 bg-stone-50/60 p-3">
                <div className="text-sm font-semibold text-stone-800">Run plan</div>
                <div className="mt-1 text-xs text-stone-600">
                  {previewData.reused_trials > 0
                    ? `${previewData.reused_trials} of ${previewData.total_trials} trial(s) already covered and reused · ${previewData.trials_to_run} trial(s) will execute`
                    : `No existing completed trials reused · ${previewData.trials_to_run} trial(s) will execute`}
                  {previewData.tasks_to_run < previewData.tasks.length ? ` · ${previewData.tasks.length - previewData.tasks_to_run} task(s) fully covered` : ""}
                </div>
                <div className="mt-2 min-w-0 overflow-x-auto rounded-lg border border-stone-200 bg-white">
                  <table className="w-full min-w-[30rem] text-xs">
                    <thead className="bg-stone-50 text-left uppercase tracking-wide text-stone-500">
                      <tr><th className="px-2.5 py-1.5">Task</th><th className="px-2.5 py-1.5">Type</th><th className="px-2.5 py-1.5">Completed available</th><th className="px-2.5 py-1.5">Reuse</th><th className="px-2.5 py-1.5">Execute</th></tr>
                    </thead>
                    <tbody className="divide-y divide-stone-100">
                      {previewData.tasks.map((t) => (
                        <tr key={t.task_id}>
                          <td className="max-w-[15rem] px-2.5 py-1.5">
                            <span className="block break-words font-mono">{t.slug}</span>
                            {t.name && t.name !== `ARC ${t.slug}` && <span className="block break-words text-[11px] text-stone-400">{t.name}</span>}
                          </td>
                          <td className="px-2.5 py-1.5"><Pill tone={t.runner_type === "arc" ? "info" : "ok"}>{t.runner_type}</Pill></td>
                          <td className="px-2.5 py-1.5">{t.available}</td>
                          <td className="px-2.5 py-1.5">{t.reused}</td>
                          <td className="px-2.5 py-1.5">{t.to_run}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {mutation.isError && <ErrorBox error={mutation.error} />}
            <div className="flex items-center gap-2">
              <button type="submit" disabled={mutation.isPending || !selectedRecipeId} className="rounded-lg bg-stone-900 px-4 py-2 text-sm font-medium text-white hover:bg-stone-800 disabled:opacity-60">
                {mutation.isPending ? "Queueing…" : "Queue run"}
              </button>
              <Link to="/runs" className="text-sm text-stone-500">Cancel</Link>
            </div>
            {recipes.data!.recipes.length === 0 && <p className="text-sm text-amber-700">No recipes yet — create one first.</p>}
          </form>
        )}
      </Card>
    </div>
  );
}
