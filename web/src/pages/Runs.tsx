import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { deleteRun, getRuns } from "../api";
import { Card, ErrorBox, PageHeader, ProgressBar, Spinner, StatusBadge } from "../components/ui";
import { fmtDate } from "../lib";

export default function Runs() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [status, setStatus] = useState("");
  const query = useQuery({ queryKey: ["runs", status], queryFn: () => getRuns(status ? { status } : undefined) });
  const deleteMutation = useMutation({
    mutationFn: deleteRun,
    onSuccess: () => {
      void queryClient.invalidateQueries();
    },
  });
  return (
    <div>
      <PageHeader
        title="Runs"
        subtitle="Recipe × suite benchmark runs. Trials fan out independently; status updates arrive live."
        actions={
          <Link to="/runs/new" className="inline-flex items-center gap-1.5 rounded-lg bg-stone-900 px-3 py-2 text-sm font-medium text-white hover:bg-stone-800">
            <Plus size={15} /> New run
          </Link>
        }
      />
      <div className="mb-4 flex gap-2">
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm">
          <option value="">All statuses</option>
          {["queued", "running", "completed", "completed_with_errors", "failed"].map((s) => (
            <option key={s} value={s}>{s}</option>
          ))}
        </select>
      </div>
      {deleteMutation.isError && <div className="mb-4"><ErrorBox error={deleteMutation.error} /></div>}
      {query.isLoading ? <Spinner /> : query.isError ? <ErrorBox error={query.error} /> : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-stone-50 text-left text-[11px] uppercase tracking-wide text-stone-500">
                <tr>
                  <th className="px-4 py-2.5">Run</th>
                  <th className="px-4 py-2.5">Recipe</th>
                  <th className="px-4 py-2.5">Suite</th>
                  <th className="px-4 py-2.5">Progress</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5">Created</th>
                  <th className="px-4 py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {query.data!.runs.map((run) => {
                  const c = run.trial_counts || {};
                  const progress = run.progress;
                  const terminal = progress?.terminal_trials ?? ((c.completed || 0) + (c.failed || 0));
                  const totalTrials = progress?.total_trials ?? Math.max(
                    Object.values(c).reduce((a, b) => a + b, 0),
                    run.trials_per_task * (run.suite?.task_count || 0),
                  );
                  const active = run.status === "queued" || run.status === "running";
                  const remainingTasks = progress?.remaining_tasks ?? run.suite?.task_count ?? 0;
                  const finishedTasks = progress?.finished_tasks ?? 0;
                  const totalTasks = progress?.total_tasks ?? run.suite?.task_count ?? 0;
                  const taskLabel = active
                    ? `${remainingTasks} task(s) remaining`
                    : remainingTasks === 0
                      ? "All tasks finished"
                      : `${remainingTasks} task(s) not run`;
                  return (
                    <tr
                      key={run.id}
                      tabIndex={0}
                      role="link"
                      onClick={() => navigate(`/runs/${run.id}`)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          navigate(`/runs/${run.id}`);
                        }
                      }}
                      className="cursor-pointer align-middle hover:bg-stone-50 focus:bg-stone-50 focus:outline-none"
                    >
                      <td className="px-4 py-2.5">
                        <Link
                          to={`/runs/${run.id}`}
                          onClick={(e) => e.stopPropagation()}
                          className="font-semibold text-emerald-800"
                        >
                          #{run.id}
                        </Link>
                      </td>
                      <td className="px-4 py-2.5">{run.recipe?.label || "—"}</td>
                      <td className="px-4 py-2.5 text-stone-600">{run.suite?.label || "—"} <span className="text-xs text-stone-400">· {run.suite?.runner_type}</span></td>
                      <td className="w-56 px-4 py-2.5">
                        <ProgressBar value={terminal} total={totalTrials || 1} />
                        <div className="mt-1 text-[11px] font-medium text-stone-600">
                          {taskLabel} · {finishedTasks}/{totalTasks} tasks finished
                        </div>
                        <div className="mt-0.5 text-[11px] text-stone-500">
                          {terminal}/{totalTrials || "—"} trials · {c.completed || 0} done · {c.failed || 0} failed · {c.running || 0} running{progress?.reused_trials ? ` · ${progress.reused_trials} reused` : ""}
                        </div>
                      </td>
                      <td className="px-4 py-2.5"><StatusBadge status={run.status} /></td>
                      <td className="px-4 py-2.5 text-xs text-stone-500">{fmtDate(run.created_at)}</td>
                      <td className="px-4 py-2.5 text-right">
                        <button
                          type="button"
                          disabled={active || deleteMutation.isPending}
                          onClick={(e) => {
                            e.stopPropagation();
                            if (window.confirm(`Delete run #${run.id}? This removes its trials, submissions, ratings and logs.`)) {
                              deleteMutation.mutate(run.id);
                            }
                          }}
                          title={active ? "Wait until the run finishes before deleting" : "Delete run"}
                          className="inline-flex items-center gap-1 rounded-md border border-rose-200 bg-white px-2 py-1 text-xs font-medium text-rose-700 hover:bg-rose-50 disabled:cursor-not-allowed disabled:opacity-40"
                        >
                          <Trash2 size={13} /> Delete
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
