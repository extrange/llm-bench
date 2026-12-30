import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Plus, X } from "lucide-react";
import { getSuite } from "../api";
import { Card, ErrorBox, PageHeader, Pill, Spinner } from "../components/ui";
import { fmtDate } from "../lib";
import type { TaskCoverage, TaskSummary } from "../types";

function CoverageBadges({ coverage }: { coverage?: TaskCoverage }) {
  if (!coverage) return <span className="text-stone-400">—</span>;
  return (
    <div className="flex flex-wrap gap-1 text-[11px]">
      <span className="rounded bg-stone-100 px-1.5 py-0.5 text-stone-600">{coverage.recipes} recipe(s)</span>
      <span className="rounded bg-stone-100 px-1.5 py-0.5 text-stone-600">{coverage.trials} trial(s)</span>
      <span className="rounded bg-stone-100 px-1.5 py-0.5 text-stone-600">{coverage.ratings} rating(s)</span>
    </div>
  );
}

export default function SuiteDetail() {
  const { id } = useParams();
  const suiteId = Number(id);
  const query = useQuery({ queryKey: ["suite", suiteId], queryFn: () => getSuite(suiteId) });
  const [selectedTask, setSelectedTask] = useState<TaskSummary | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSelectedTask(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => setSelectedTask(null), [suiteId]);

  if (query.isLoading) return <Spinner />;
  if (query.isError) return <ErrorBox error={query.error} />;
  const suite = query.data!;
  const breakdown = Object.entries(suite.task_types).map(([kind, n]) => `${n} ${kind}`).join(" + ");

  return (
    <div>
      <PageHeader
        title={<span className="flex items-center gap-3">{suite.label} {suite.is_current && <Pill tone="ok">current</Pill>}</span>}
        subtitle={<span><Pill tone={suite.runner_type === "mixed" || suite.runner_type === "agentic" ? "ok" : "info"}>{suite.runner_type}</Pill> {suite.description}{breakdown ? ` · ${breakdown}` : ""}</span>}
        actions={
          <>
            <Link to="/suites" className="inline-flex items-center gap-1.5 rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"><ArrowLeft size={15} /> Versions</Link>
            <Link to={`/suites/new?from=${suite.id}`} className="inline-flex items-center gap-1.5 rounded-lg bg-stone-900 px-3 py-2 text-sm font-medium text-white hover:bg-stone-800"><Plus size={15} /> New version from this</Link>
          </>
        }
      />
      <div className="mb-4 rounded-lg border border-stone-200 bg-stone-50 px-3 py-2 text-sm text-stone-600">
        Published suite versions are immutable. To change the task selection, edit a task, or add a task, create a new version. Task revisions and results are shared across versions when the revision is unchanged.
      </div>
      <div className="grid gap-4 lg:grid-cols-[1.5fr_1fr]">
        <div>
          <div className="mb-2 flex items-center justify-between">
            <h2 className="text-base font-semibold">Tasks ({suite.tasks.length})</h2>
          </div>
          <Card className="overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-stone-50 text-left text-[11px] uppercase tracking-wide text-stone-500"><tr><th className="px-4 py-2">Type</th><th className="px-4 py-2">Revision</th><th className="px-4 py-2">Slug</th><th className="px-4 py-2">Name</th><th className="px-4 py-2">Existing results</th><th className="px-4 py-2">Prompt / preview</th></tr></thead>
                <tbody className="divide-y divide-stone-100">
                  {suite.tasks.map((t) => (
                    <tr key={t.id} className="cursor-pointer align-top hover:bg-stone-50" onClick={() => setSelectedTask(t)}>
                      <td className="px-4 py-2.5"><Pill tone={t.runner_type === "arc" ? "info" : "ok"}>{t.runner_type}</Pill></td>
                      <td className="px-4 py-2.5 text-xs text-stone-500">r{t.revision}</td>
                      <td className="px-4 py-2.5 font-mono text-xs">{t.slug}</td>
                      <td className="px-4 py-2.5">{t.name}</td>
                      <td className="px-4 py-2.5"><CoverageBadges coverage={t.coverage} /></td>
                      <td className="max-w-md px-4 py-2.5 text-xs text-stone-600">{t.prompt ? (t.prompt.length > 200 ? `${t.prompt.slice(0, 200)}…` : t.prompt) : "—"}</td>
                    </tr>
                  ))}
                  {suite.tasks.length === 0 && <tr><td colSpan={6} className="px-4 py-6 text-center text-stone-500">No tasks in this version.</td></tr>}
                </tbody>
              </table>
            </div>
          </Card>
          <p className="mt-2 text-xs text-stone-500">Click a task to view its details and existing coverage.</p>
        </div>
        <div className="space-y-4">
          <Card className="p-4">
            <div className="flex items-center justify-between text-sm font-semibold"><span>Version info</span><span className="text-xs font-normal text-stone-500">{fmtDate(suite.created_at)}</span></div>
            <div className="mt-2 grid gap-1 text-xs text-stone-600">
              <div><span className="text-stone-400">Label:</span> {suite.label}</div>
              <div><span className="text-stone-400">Tasks:</span> {suite.task_count}{breakdown ? ` (${breakdown})` : ""}</div>
              <div><span className="text-stone-400">Runner:</span> {suite.runner_type}</div>
            </div>
          </Card>
          <Card className="p-4">
            <div className="text-sm font-semibold">Manifest</div>
            <pre className="mono mt-2 max-h-64 overflow-auto rounded-lg bg-stone-50 p-3 text-[11px] text-stone-600">{JSON.stringify(suite.manifest, null, 2)}</pre>
          </Card>
        </div>
      </div>

      {selectedTask && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/40 p-4" onClick={() => setSelectedTask(null)}>
          <div className="max-h-[85vh] w-full max-w-3xl overflow-hidden rounded-xl bg-white shadow-xl" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-start justify-between gap-4 border-b border-stone-200 px-5 py-3">
              <div>
                <div className="flex items-center gap-2 text-base font-semibold">{selectedTask.name} <Pill tone={selectedTask.runner_type === "arc" ? "info" : "ok"}>{selectedTask.runner_type}</Pill></div>
                <div className="mt-0.5 font-mono text-xs text-stone-500">{selectedTask.task_key} · rev {selectedTask.revision} · {selectedTask.slug}</div>
              </div>
              <button type="button" onClick={() => setSelectedTask(null)} className="rounded-lg p-1.5 text-stone-400 hover:bg-stone-100 hover:text-stone-700" aria-label="Close task details"><X size={17} /></button>
            </div>
            <div className="max-h-[70vh] space-y-4 overflow-auto p-5">
              <div>
                <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-stone-500">Existing results for this revision</div>
                <div className="flex flex-wrap items-center gap-2 text-xs text-stone-600">
                  <span>{selectedTask.coverage?.recipes ?? 0} recipe(s) with completed trials</span>
                  <span>· {selectedTask.coverage?.trials ?? 0} trial(s)</span>
                  <span>· {selectedTask.coverage?.ratings ?? 0} rating(s)</span>
                  <span>· used in {selectedTask.coverage?.versions ?? 0} version(s)</span>
                </div>
                <div className="mt-1 text-[11px] text-stone-500">Results are reused automatically for the same recipe and task revision in new suite versions. Editing a task creates a new revision, which starts without reused results.</div>
              </div>
              <div>
                <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-stone-500">Prompt</div>
                <div className="whitespace-pre-wrap rounded-lg bg-stone-50 p-3 text-sm leading-relaxed text-stone-800">{selectedTask.prompt || "—"}</div>
              </div>
              {selectedTask.runner_type === "arc" ? (
                <div>
                  <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-stone-500">Task configuration</div>
                  <div className="rounded-lg bg-stone-50 p-3 text-xs text-stone-600">ARC task data is embedded from the official evaluation set. Prompts and expected outputs are generated per test pair at run time.</div>
                </div>
              ) : selectedTask.config && Object.keys(selectedTask.config).length > 0 ? (
                <div>
                  <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-stone-500">Task configuration</div>
                  <pre className="mono max-h-72 overflow-auto rounded-lg bg-stone-50 p-3 text-[11px] text-stone-700">{JSON.stringify(selectedTask.config, null, 2)}</pre>
                </div>
              ) : (
                <div>
                  <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-stone-500">Task configuration</div>
                  <div className="rounded-lg bg-stone-50 p-3 text-xs text-stone-500">No extra config fields; config keys: {selectedTask.config_keys.join(", ") || "—"}.</div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
