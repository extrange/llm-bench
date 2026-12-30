import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Activity, Cpu, FlaskConical, Gauge, Plus, Star, Trophy } from "lucide-react";
import { getDashboard } from "../api";
import { Card, ErrorBox, PageHeader, ProgressBar, Spinner, StatusBadge } from "../components/ui";
import { fmtContext, fmtDate, fmtDuration, fmtNumber } from "../lib";

function Stat({ label, value, icon, sub }: { label: string; value: string | number; icon: React.ReactNode; sub?: string }) {
  return (
    <Card className="p-4">
      <div className="flex items-start justify-between">
        <div>
          <div className="text-xs font-medium uppercase tracking-wide text-stone-500">{label}</div>
          <div className="mt-1 text-2xl font-semibold tracking-tight">{value}</div>
          {sub && <div className="mt-0.5 text-xs text-stone-500">{sub}</div>}
        </div>
        <div className="rounded-lg bg-stone-100 p-2 text-stone-600">{icon}</div>
      </div>
    </Card>
  );
}

function trialProgress(counts: Record<string, number>) {
  const completed = counts.completed || 0;
  const failed = counts.failed || 0;
  const running = counts.running || 0;
  const pending = counts.pending || 0;
  const total = completed + failed + running + pending;
  return { completed, failed, running, pending, total };
}

export default function Dashboard() {
  const query = useQuery({ queryKey: ["dashboard"], queryFn: getDashboard, refetchInterval: 5000 });
  if (query.isLoading) return <Spinner label="Loading dashboard…" />;
  if (query.isError) return <ErrorBox error={query.error} />;
  const data = query.data!;
  const atlas = data.atlas || {};
  const gpu = atlas.gpu;
  const gpuPct = gpu?.memory_used_mb && gpu?.memory_total_mb ? (gpu.memory_used_mb / gpu.memory_total_mb) * 100 : 0;
  const current = (atlas.current || {}) as Record<string, unknown>;
  const effective = (atlas.effective || {}) as Record<string, unknown>;

  return (
    <div>
      <PageHeader
        title="Dashboard"
        subtitle="Atlas benchmark control, live runs, and recent results."
        actions={
          <>
            <Link to="/runs/new" className="inline-flex items-center gap-1.5 rounded-lg bg-stone-900 px-3 py-2 text-sm font-medium text-white hover:bg-stone-800">
              <Plus size={15} /> New run
            </Link>
            <Link to="/rate" className="inline-flex items-center gap-1.5 rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50">
              <Star size={15} /> Rate
            </Link>
            <Link to="/recipes/new" className="inline-flex items-center gap-1.5 rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50">
              <FlaskConical size={15} /> New recipe
            </Link>
          </>
        }
      />
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <Stat label="Recipes" value={data.counts.recipes} icon={<FlaskConical size={18} />} />
        <Stat label="Suite versions" value={data.counts.suites} icon={<Activity size={18} />} />
        <Stat label="Runs" value={data.counts.runs} icon={<Gauge size={18} />} sub={`${data.counts.running_runs} running · ${data.counts.queued_runs} queued`} />
        <Stat label="Submissions" value={data.counts.submissions} icon={<Trophy size={18} />} />
        <Stat label="Ratings" value={data.counts.ratings} icon={<Star size={18} />} />
      </div>

      <div className="mt-5 grid gap-4 xl:grid-cols-[1.35fr_1fr]">
        <Card className="p-5">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm font-semibold">
              <Cpu size={16} /> Atlas
              <span className={`ml-1 h-2 w-2 rounded-full ${atlas.ok ? "bg-emerald-500" : "bg-rose-500"}`} />
            </div>
            {atlas.ok ? (
              <span className="text-xs text-stone-500">model {atlas.model_ready ? "ready" : "not ready"}</span>
            ) : (
              <span className="text-xs text-rose-600">helper unreachable</span>
            )}
          </div>
          {!atlas.ok ? (
            <div className="text-sm text-stone-500">{atlas.error || "No status available"}</div>
          ) : (
            <>
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <div className="text-xs uppercase tracking-wide text-stone-500">Loaded recipe</div>
                  <div className="mt-1 font-medium">
                    {current.recipe_id ? `#${String(current.recipe_id)}` : "default model unit"}{" "}
                    <span className="text-sm font-normal text-stone-500">{String(current.engine || "")}</span>
                  </div>
                  <div className="mt-1 text-xs text-stone-500">
                    {effective.data ? `${(effective.data as unknown[]).length} model(s) listed` : "No effective config"}
                  </div>
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {Object.entries(atlas.units || {}).map(([name, state]) => (
                      <span key={name} className="rounded-md bg-stone-100 px-2 py-0.5 text-[11px] text-stone-600">
                        {name.replace(".service", "")}: {state}
                      </span>
                    ))}
                  </div>
                </div>
                <div>
                  <div className="flex items-baseline justify-between text-xs uppercase tracking-wide text-stone-500">
                    <span>GPU memory</span>
                    <span className="font-mono text-stone-700">
                      {fmtNumber(gpu?.memory_used_mb, 0)} / {fmtNumber(gpu?.memory_total_mb, 0)} MB
                    </span>
                  </div>
                  <div className="mt-2 h-2 overflow-hidden rounded-full bg-stone-200">
                    <div className="h-full rounded-full bg-emerald-600 transition-all" style={{ width: `${Math.min(100, gpuPct)}%` }} />
                  </div>
                  <div className="mt-2 flex gap-4 text-xs text-stone-500">
                    <span>util {fmtNumber(gpu?.utilization_pct, 0, "%")}</span>
                    <span>power {fmtNumber(gpu?.power_w, 0, " W")}</span>
                    <span>temp {fmtNumber(gpu?.temperature_c, 0, "°C")}</span>
                  </div>
                  <div className="mt-1 text-xs text-stone-400">{gpu?.name}</div>
                </div>
              </div>
              {atlas.last_apply_error && (
                <div className="mt-3 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">{atlas.last_apply_error}</div>
              )}
            </>
          )}
        </Card>

        <Card className="p-5">
          <div className="mb-3 text-sm font-semibold">Active runs</div>
          {data.active_runs.length === 0 ? (
            <div className="text-sm text-stone-500">No queued or running runs.</div>
          ) : (
            <div className="space-y-3">
              {data.active_runs.slice(0, 4).map((run) => {
                const p = trialProgress(run.trial_counts || {});
                const progress = run.progress;
                const terminal = progress?.terminal_trials ?? (p.completed + p.failed);
                const totalTrials = progress?.total_trials ?? p.total;
                return (
                  <Link key={run.id} to={`/runs/${run.id}`} className="block rounded-lg border border-stone-200 p-3 hover:border-stone-300">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-medium">#{run.id} · {run.recipe?.label || "—"}</span>
                      <StatusBadge status={run.status} />
                    </div>
                    <div className="mt-1 text-xs text-stone-500">{run.suite?.label}</div>
                    <div className="mt-2">
                      <ProgressBar value={terminal} total={totalTrials || 1} />
                      <div className="mt-1 flex justify-between text-[11px] text-stone-500">
                        <span>{progress ? `${progress.remaining_tasks} task(s) remaining` : `${p.completed} done · ${p.failed} failed · ${p.running} running`}</span>
                        <span>{terminal}/{totalTrials || "—"} trials</span>
                      </div>
                    </div>
                  </Link>
                );
              })}
            </div>
          )}
        </Card>
      </div>

      <div className="mt-5">
        <Card className="overflow-hidden">
          <div className="flex items-center justify-between border-b border-stone-200 px-4 py-3">
            <div className="text-sm font-semibold">Recent runs</div>
            <Link to="/runs" className="text-xs font-medium text-emerald-700">View all →</Link>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-stone-50 text-left text-[11px] uppercase tracking-wide text-stone-500">
                <tr>
                  <th className="px-4 py-2">Run</th>
                  <th className="px-4 py-2">Recipe</th>
                  <th className="px-4 py-2">Suite</th>
                  <th className="px-4 py-2">Trials</th>
                  <th className="px-4 py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {data.recent_runs.map((run) => {
                  const p = trialProgress(run.trial_counts || {});
                  const progress = run.progress;
                  const terminal = progress?.terminal_trials ?? (p.completed + p.failed);
                  const totalTrials = progress?.total_trials ?? (p.total || run.trials_per_task * (run.suite?.task_count || 0));
                  return (
                    <tr key={run.id} className="hover:bg-stone-50">
                      <td className="px-4 py-2"><Link className="font-medium text-emerald-800" to={`/runs/${run.id}`}>#{run.id}</Link></td>
                      <td className="px-4 py-2">{run.recipe?.label || "—"}</td>
                      <td className="px-4 py-2 text-stone-600">{run.suite?.label || "—"}</td>
                      <td className="px-4 py-2 text-stone-600">{terminal}/{totalTrials || "—"} trials{progress && progress.remaining_tasks > 0 ? ` · ${progress.remaining_tasks} task(s) left` : ""}</td>
                      <td className="px-4 py-2"><StatusBadge status={run.status} /></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </div>
  );
}
