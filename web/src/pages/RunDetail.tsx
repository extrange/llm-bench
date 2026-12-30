import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink, Image as ImageIcon, Trash2 } from "lucide-react";
import { deleteRun, getRun, getRunModelEvents } from "../api";
import { useRunEventStream } from "../hooks";
import GenerationStream from "../components/GenerationStream";
import { Card, ErrorBox, PageHeader, Pill, ProgressBar, Spinner, StatusBadge } from "../components/ui";
import { fmtDate, fmtDuration, fmtNumber } from "../lib";
import type { Trial } from "../types";

function trialSummary(t: Trial): string {
  const d = t.objective_details || {};
  if (typeof d.n_tests === "number") return `${d.n_exact ?? 0}/${d.n_tests} exact`;
  if (t.objective_score !== null) return `score ${t.objective_score.toFixed(3)}`;
  return "—";
}

export default function RunDetail() {
  const params = useParams();
  const runId = Number(params.id);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const deleteMutation = useMutation({
    mutationFn: () => deleteRun(runId),
    onSuccess: () => {
      void queryClient.invalidateQueries();
      navigate("/runs");
    },
  });
  const runQuery = useQuery({ queryKey: ["run", runId], queryFn: () => getRun(runId), refetchInterval: 5000 });
  const historyQuery = useQuery({ queryKey: ["run-model-events", runId], queryFn: () => getRunModelEvents(runId), enabled: !!runId });
  const [cursor, setCursor] = useState<number | null>(null);
  const initialized = useRef(false);
  const stream = useRunEventStream(runId, cursor);
  const [selectedTrialId, setSelectedTrialId] = useState<number | null>(null);

  useEffect(() => {
    initialized.current = false;
    setCursor(null);
    setSelectedTrialId(null);
  }, [runId]);

  useEffect(() => {
    if (initialized.current) return;
    if (!runQuery.data || !historyQuery.data) return;
    initialized.current = true;
    stream.addHistory(historyQuery.data.events);
    setCursor(Math.max(runQuery.data.last_event_id, historyQuery.data.last_id));
  }, [runQuery.data, historyQuery.data, stream]);

  const events = useMemo(() => {
    const map = new Map<number, typeof stream.events[number]>();
    for (const e of [...(historyQuery.data?.events || []), ...stream.events]) map.set(e.id, e);
    return [...map.values()].sort((a, b) => a.id - b.id);
  }, [historyQuery.data, stream.events]);

  if (runQuery.isLoading) return <Spinner label="Loading run…" />;
  if (runQuery.isError) return <ErrorBox error={runQuery.error} />;
  const data = runQuery.data!;
  const run = data.run;
  const counts = run.trial_counts || {};
  const progress = run.progress;
  const totalTrials = progress?.total_trials ?? Math.max(
    Object.values(counts).reduce((a, b) => a + b, 0),
    run.trials_per_task * (run.suite?.task_count || 0),
  );
  const terminalTrials = progress?.terminal_trials ?? ((counts.completed || 0) + (counts.failed || 0));
  const pct = totalTrials ? Math.round((terminalTrials / totalTrials) * 100) : 0;
  const finishedTasks = progress?.finished_tasks ?? 0;
  const totalTasks = progress?.total_tasks ?? run.suite?.task_count ?? 0;
  const remainingTasks = progress?.remaining_tasks ?? Math.max(0, totalTasks - finishedTasks);

  return (
    <div>
      <PageHeader
        title={<span className="flex items-center gap-3">Run #{run.id} <StatusBadge status={run.status} /></span>}
        subtitle={
          <span>
            <Link to={`/recipes/${run.recipe_id}`} className="text-emerald-800 hover:underline">{run.recipe?.label}</Link>
            {" · "}
            <Link to={`/suites/${run.suite_id}`} className="text-emerald-800 hover:underline">{run.suite?.label}</Link>
            {" · "}{run.suite?.runner_type} · {run.trials_per_task}× trials · {run.harness_version}
          </span>
        }
        actions={
          <>
            <Link to="/runs" className="inline-flex items-center gap-1.5 rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50">
              <ArrowLeft size={15} /> Runs
            </Link>
            {run.status !== "queued" && run.status !== "running" && (
              <button
                type="button"
                disabled={deleteMutation.isPending}
                onClick={() => {
                  if (window.confirm(`Delete run #${run.id}? This removes its trials, submissions, ratings and logs.`)) {
                    deleteMutation.mutate();
                  }
                }}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 bg-white px-3 py-2 text-sm font-medium text-rose-700 hover:bg-rose-50 disabled:opacity-50"
              >
                <Trash2 size={15} /> Delete run
              </button>
            )}
          </>
        }
      />
      {run.error && <div className="mb-4"><ErrorBox error={run.error} /></div>}
      {deleteMutation.isError && <div className="mb-4"><ErrorBox error={deleteMutation.error} /></div>}

      <div className="mb-5 grid gap-3 md:grid-cols-4">
        <Card className="p-4">
          <div className="text-xs uppercase tracking-wide text-stone-500">Progress</div>
          <div className="mt-1 flex items-baseline justify-between">
            <span className="text-2xl font-semibold">{pct}%</span>
            <span className="text-sm text-stone-500">{terminalTrials}/{totalTrials || "—"} trials</span>
          </div>
          <ProgressBar value={terminalTrials} total={totalTrials || 1} className="mt-2" />
          <div className="mt-1 text-xs font-medium text-stone-600">
            {remainingTasks} task(s) remaining · {finishedTasks}/{totalTasks} tasks finished
          </div>
          <div className="mt-0.5 text-xs text-stone-500">{counts.running || 0} running · {counts.failed || 0} failed{progress?.reused_trials ? ` · ${progress.reused_trials} reused` : ""}</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs uppercase tracking-wide text-stone-500">Recipe</div>
          <div className="mt-1 font-medium">{run.recipe?.label || "—"}</div>
          <div className="mt-1 text-xs text-stone-500">{run.recipe?.engine} · {run.recipe?.model?.quant || "no quant"}</div>
          <div className="mt-1 text-xs text-stone-500">{run.recipe?.max_context ? `${Math.round(run.recipe.max_context / 1024)}k ctx` : "—"}</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs uppercase tracking-wide text-stone-500">Suite</div>
          <div className="mt-1 font-medium">{run.suite?.label || "—"}</div>
          <div className="mt-1 text-xs text-stone-500">{run.suite?.task_count} tasks · {run.suite?.runner_type}</div>
          <div className="mt-1 text-xs text-stone-500">{run.reuse_existing ? "Reuses completed trials when available" : "Runs fresh trials"}</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs uppercase tracking-wide text-stone-500">Timeline</div>
          <div className="mt-1 text-sm">Started {fmtDate(run.started_at)}</div>
          <div className="text-sm">Completed {fmtDate(run.completed_at)}</div>
          <div className="mt-1 text-xs text-stone-500">Created {fmtDate(run.created_at)}</div>
        </Card>
      </div>

      <Card className="mb-5 overflow-hidden">
        <div className="flex items-center justify-between border-b border-stone-200 px-4 py-3">
          <div className="text-sm font-semibold">Trials ({data.trials.length}){data.trials.some((t) => t.reused) ? <span className="ml-2 text-xs font-normal text-stone-500">{data.trials.filter((t) => t.reused).length} reused</span> : null}</div>
          {selectedTrialId !== null && (
            <button onClick={() => setSelectedTrialId(null)} className="text-xs font-medium text-emerald-700">Clear trial filter</button>
          )}
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-stone-50 text-left text-[11px] uppercase tracking-wide text-stone-500">
              <tr>
                <th className="px-4 py-2">#</th>
                <th className="px-4 py-2">Task</th>
                <th className="px-4 py-2">Attempt</th>
                <th className="px-4 py-2">Status</th>
                <th className="px-4 py-2">Result</th>
                <th className="px-4 py-2">Tokens</th>
                <th className="px-4 py-2">Duration</th>
                <th className="px-4 py-2">Artifact</th>
                <th className="px-4 py-2">Error</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-100">
              {data.trials.map((trial) => {
                const selected = selectedTrialId === trial.id;
                const peak = (trial.metrics?.peak_vram_mb as number | undefined) ?? null;
                return (
                  <tr
                    key={trial.id}
                    onClick={() => { if (!trial.reused) setSelectedTrialId(selected ? null : trial.id); }}
                    className={`align-top ${trial.reused ? "" : "cursor-pointer"} ${selected ? "bg-emerald-50/70" : "hover:bg-stone-50"}`}
                  >
                    <td className="px-4 py-2.5 font-mono text-xs text-stone-500">{trial.id}</td>
                    <td className="px-4 py-2.5">
                      <div className="font-medium">{trial.task?.slug || "—"}</div>
                      <div className="text-xs text-stone-500">{trial.task?.name}</div>
                    </td>
                    <td className="px-4 py-2.5 text-xs text-stone-500">
                      <div>{trial.attempt_index + 1}</div>
                      {trial.reused && (
                        <div className="mt-0.5 flex flex-wrap items-center gap-1">
                          <Pill tone="info">reused</Pill>
                          {trial.reused_from_run_id != null && (
                            <Link
                              to={`/runs/${trial.reused_from_run_id}`}
                              onClick={(e) => e.stopPropagation()}
                              className="text-[11px] text-emerald-800 hover:underline"
                            >
                              run #{trial.reused_from_run_id}
                            </Link>
                          )}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-2.5"><StatusBadge status={trial.status} /></td>
                    <td className="px-4 py-2.5 text-xs">
                      <div>{trialSummary(trial)}</div>
                      {peak !== null && <div className="text-stone-400">{fmtNumber(peak, 0)} MB VRAM</div>}
                    </td>
                    <td className="px-4 py-2.5 text-xs text-stone-500">
                      {(trial.tokens?.prompt_tokens as number | undefined)?.toLocaleString() ?? "—"} /{" "}
                      {(trial.tokens?.completion_tokens as number | undefined)?.toLocaleString() ?? "—"}
                    </td>
                    <td className="px-4 py-2.5 text-xs">{fmtDuration(trial.duration_s)}</td>
                    <td className="px-4 py-2.5">
                      {trial.submission ? (
                        <div className="flex items-center gap-2">
                          <a href={trial.submission.artifact_url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} className="inline-flex items-center gap-1 text-xs font-medium text-emerald-800 hover:underline">
                            <ExternalLink size={12} /> preview
                          </a>
                          {trial.submission.screenshots.length > 0 && (
                            <span className="inline-flex items-center gap-1 text-[11px] text-stone-500" title={`${trial.submission.screenshots.length} screenshot(s)`}>
                              <ImageIcon size={12} /> {trial.submission.screenshots.length}
                            </span>
                          )}
                        </div>
                      ) : <span className="text-xs text-stone-400">—</span>}
                    </td>
                    <td className="max-w-xs px-4 py-2.5 text-xs text-rose-700">{trial.error ? trial.error.slice(0, 180) : ""}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      <GenerationStream
        events={events}
        trials={data.trials.filter((t) => !t.reused)}
        selectedTrialId={selectedTrialId}
        onTrialChange={setSelectedTrialId}
        connected={stream.connected && cursor !== null}
      />

      <div className="mt-5 grid gap-4 lg:grid-cols-2">
        <details className="rounded-xl border border-stone-200 bg-white p-4">
          <summary className="cursor-pointer text-sm font-semibold">Atlas state & effective config</summary>
          <pre className="mono mt-3 max-h-96 overflow-auto rounded-lg bg-stone-50 p-3 text-[11px] text-stone-600">
            {JSON.stringify(run.atlas_state || {}, null, 2)}
          </pre>
        </details>
        <details className="rounded-xl border border-stone-200 bg-white p-4">
          <summary className="cursor-pointer text-sm font-semibold">Recipe payload & suite manifest</summary>
          <pre className="mono mt-3 max-h-96 overflow-auto rounded-lg bg-stone-50 p-3 text-[11px] text-stone-600">
            {JSON.stringify({ recipe: run.recipe_payload, suite: run.suite_manifest, settings: run.settings }, null, 2)}
          </pre>
        </details>
      </div>
    </div>
  );
}
