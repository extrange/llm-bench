import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { CartesianGrid, Cell, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from "recharts";
import { getLeaderboard } from "../api";
import { Card, ErrorBox, PageHeader, Spinner } from "../components/ui";
import { fmtContext, fmtNumber } from "../lib";
import type { Throughput } from "../types";

function ThroughputCell({ throughput, field, showTokens = true }: { throughput: Throughput | null; field: "decode_tps" | "prefill_tps"; showTokens?: boolean }) {
  const value = throughput?.[field];
  if (value === null || value === undefined) return <span className="text-stone-400">—</span>;
  const source = field === "decode_tps" ? throughput?.decode_source : throughput?.prefill_source;
  const tokenDetail =
    field === "decode_tps"
      ? throughput?.decode_tokens != null
        ? `${fmtNumber(throughput.decode_tokens, 0)} / ${fmtNumber(throughput.max_decode_tokens ?? 10000, 0)} tokens`
        : null
      : throughput?.prefill_tokens != null
        ? `${fmtNumber(throughput.prefill_tokens, 0)} prompt tokens`
        : null;
  return (
    <div title={source ? `From latest ${source} measurement` : undefined}>
      <span>{fmtNumber(value, 1)} t/s</span>
      {showTokens && tokenDetail && <div className="text-[11px] text-stone-500">{tokenDetail}</div>}
    </div>
  );
}

function pct(value: number | null | undefined, digits = 1) {
  if (value === null || value === undefined) return "—";
  return `${(value * 100).toFixed(digits)}%`;
}

export default function Leaderboard() {
  const [suiteId, setSuiteId] = useState<number | undefined>(undefined);
  const query = useQuery({
    queryKey: ["leaderboard", suiteId ?? "default"],
    queryFn: () => getLeaderboard(suiteId),
  });
  if (query.isLoading) return <Spinner label="Loading leaderboard…" />;
  if (query.isError) return <ErrorBox error={query.error} />;
  const data = query.data!;
  const suite = data.suite;
  const chartData = data.pareto.filter((p) => p.x !== null).map((p) => ({ ...p, x: p.x as number }));
  const excluded = data.pareto.length - chartData.length;
  const mainMetric = data.subjective.length > 0 ? "subjective" : "objective";
  const currentSuite = data.suites.find((s) => s.is_current) ?? data.suites[0];
  const selectedSuite = suiteId ?? currentSuite?.id;
  const objectiveTasks = data.objective_tasks_total ?? suite?.task_types?.arc ?? 0;
  const subjectiveTasks = data.subjective_tasks_total ?? suite?.task_types?.agentic ?? 0;

  return (
    <div>
      <PageHeader
        title="Leaderboard"
        subtitle="Per-suite ranking. Objective = ARC exact-match puzzles; subjective = blind pairwise ratings of web tasks. Combined = 50% objective accuracy + 50% subjective win probability."
        actions={
          <div className="flex flex-wrap gap-2">
            <select value={selectedSuite ?? ""} onChange={(e) => setSuiteId(e.target.value ? Number(e.target.value) : undefined)} className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm">
              {data.suites.map((s) => <option key={s.id} value={s.id}>{s.label}{s.is_current ? " (current)" : ""} · {s.task_count} tasks</option>)}
            </select>
          </div>
        }
      />
      {!suite ? <Card className="p-6 text-sm text-stone-500">No suites yet.</Card> : (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-2 text-sm text-stone-500">
            <span className="font-medium text-stone-700">{suite.label}</span>
            <span>· {objectiveTasks} ARC task(s) (objective)</span>
            <span>· {subjectiveTasks} web task(s) (subjective)</span>
            {data.rating_count > 0 && <span>· {data.rating_count} blind ratings</span>}
          </div>

          {data.rankings.length === 0 ? (
            <Card className="p-6 text-sm text-stone-500">No completed runs or ratings for this suite yet.</Card>
          ) : (
            <Card className="overflow-hidden">
              <div className="border-b border-stone-200 px-4 py-3">
                <div className="text-sm font-semibold">Combined ranking</div>
                <div className="mt-0.5 text-xs text-stone-500">
                  Combined = 50% objective accuracy + 50% subjective win probability. Shown only when both an objective score and subjective ratings exist. Throughput comes from the latest profile measurement (falling back to max-context).
                </div>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-stone-50 text-left text-[11px] uppercase tracking-wide text-stone-500">
                    <tr>
                      <th className="px-4 py-2">#</th>
                      <th className="px-4 py-2">Recipe</th>
                      <th className="px-4 py-2">Combined</th>
                      <th className="px-4 py-2">Objective (ARC)</th>
                      <th className="px-4 py-2">Subjective (web)</th>
                      <th className="px-4 py-2">Decode tok/s</th>
                      <th className="px-4 py-2">Prefill tok/s</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-stone-100">
                    {data.rankings.map((r, idx) => (
                      <tr key={r.id} className="align-top">
                        <td className="px-4 py-2.5 text-stone-500">{idx + 1}</td>
                        <td className="px-4 py-2.5">
                          <Link className="font-medium text-emerald-800" to={`/recipes/${r.recipe.id}`}>{r.recipe.name}</Link>
                          <div className="text-xs text-stone-500">{r.recipe.engine} · {r.recipe.model?.quant || "no quant"}</div>
                        </td>
                        <td className="px-4 py-2.5">
                          {r.combined_score === null ? (
                            <div title="Requires both an objective ARC score and subjective web ratings">
                              <span className="text-stone-400">—</span>
                              <div className="text-[11px] text-stone-400">{r.categories_available}/{r.categories_total} categories</div>
                            </div>
                          ) : (
                            <span className="font-semibold">{pct(r.combined_score)}</span>
                          )}
                        </td>
                        <td className="px-4 py-2.5">
                          {r.objective ? (
                            <>
                              <div className="font-medium">{pct(r.objective.mean)} <span className="font-normal text-stone-500">± {pct(r.objective.se)}</span></div>
                              <div className="text-[11px] text-stone-500">{r.objective.n_tasks} of {r.objective.total_tasks} ARC task(s) scored · {r.objective.n_trials} trial(s)</div>
                            </>
                          ) : <span className="text-stone-400">—</span>}
                        </td>
                        <td className="px-4 py-2.5">
                          {r.subjective ? (
                            <>
                              <div className="font-medium">{fmtNumber(r.subjective.rating, 0)} Elo <span className="font-normal text-stone-500">± {fmtNumber(r.subjective.se, 0)}</span></div>
                              <div className="text-[11px] text-stone-500">
                                Win prob {pct(r.subjective.win_probability, 0)} · {r.subjective.matches} comparison(s)
                              </div>
                            </>
                          ) : <span className="text-stone-400">—</span>}
                        </td>
                        <td className="px-4 py-2.5"><ThroughputCell throughput={r.throughput} field="decode_tps" /></td>
                        <td className="px-4 py-2.5"><ThroughputCell throughput={r.throughput} field="prefill_tps" /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}

          <div className="mt-4 grid gap-4 xl:grid-cols-2">
            {data.objective.length > 0 && (
              <Card className="overflow-hidden">
                <div className="border-b border-stone-200 px-4 py-3">
                  <div className="text-sm font-semibold">Objective accuracy — ARC-AGI-2 exact match</div>
                  <div className="mt-0.5 text-xs text-stone-500">Mean averages each task first (equal task weight), then across tasks. Each task is evaluated with independent trials; 2 tasks × 3 trials = 6 trials.</div>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="bg-stone-50 text-left text-[11px] uppercase tracking-wide text-stone-500">
                      <tr>
                        <th className="px-4 py-2">Recipe</th>
                        <th className="px-4 py-2">Accuracy</th>
                        <th className="px-4 py-2">± SE</th>
                        <th className="px-4 py-2">ARC tasks scored</th>
                        <th className="px-4 py-2">Trials completed</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-stone-100">
                      {data.objective.map((o) => (
                        <tr key={o.recipe.id}>
                          <td className="px-4 py-2">
                            <Link className="font-medium text-emerald-800" to={`/recipes/${o.recipe.id}`}>{o.recipe.name}</Link>
                            <div className="text-xs text-stone-500">{o.recipe.engine} · {o.recipe.model?.quant}</div>
                          </td>
                          <td className="px-4 py-2 font-semibold">{pct(o.mean)}</td>
                          <td className="px-4 py-2 text-stone-500">± {pct(o.se)}</td>
                          <td className="px-4 py-2">{o.n_tasks} of {o.total_tasks ?? objectiveTasks}</td>
                          <td className="px-4 py-2">{o.n_trials} completed</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>
            )}
            {data.subjective.length > 0 && (
              <Card className="overflow-hidden">
                <div className="border-b border-stone-200 px-4 py-3">
                  <div className="text-sm font-semibold">Subjective Elo — blind web ratings</div>
                  <div className="mt-0.5 text-xs text-stone-500">Bradley–Terry from blind pairwise votes on web submissions. Anchored at 1500; ties split half a win; both-bad excluded. Comparisons = blind pairwise ratings involving that recipe.</div>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="bg-stone-50 text-left text-[11px] uppercase tracking-wide text-stone-500">
                      <tr>
                        <th className="px-4 py-2">Recipe</th>
                        <th className="px-4 py-2">Elo</th>
                        <th className="px-4 py-2">± SE</th>
                        <th className="px-4 py-2">Win probability</th>
                        <th className="px-4 py-2">Comparisons</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-stone-100">
                      {data.subjective.map((s) => (
                        <tr key={s.recipe.id}>
                          <td className="px-4 py-2">
                            <Link className="font-medium text-emerald-800" to={`/recipes/${s.recipe.id}`}>{s.recipe.name}</Link>
                            <div className="text-xs text-stone-500">{s.recipe.engine} · {s.recipe.model?.quant}</div>
                          </td>
                          <td className="px-4 py-2 font-semibold">{fmtNumber(s.rating, 0)}</td>
                          <td className="px-4 py-2 text-stone-500">± {fmtNumber(s.se, 0)}</td>
                          <td className="px-4 py-2">{pct(s.win_probability, 0)}</td>
                          <td className="px-4 py-2">{s.matches}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="border-t border-stone-100 px-4 py-2 text-xs text-stone-500">Win probability is the Bradley–Terry expected win rate against the other rated recipes in this suite (not a raw trial fraction). Overlapping uncertainty ranges are not a strict ordering.</div>
              </Card>
            )}
          </div>

          {data.pareto.length > 0 && (
            <>
              <div className="mb-2 mt-6">
                <h2 className="text-base font-semibold">Pareto: quality vs peak VRAM at max configured context</h2>
                <div className="mt-0.5 text-xs text-stone-500">
                  Lower peak VRAM is better. Frontier marks recipes where no other recipe reaches at least this quality with lower peak VRAM. VRAM comes from the max-context measurement; missing measurements omit a recipe from the chart.
                </div>
              </div>
              {chartData.length > 0 ? (
                <Card className="p-4">
                  <div className="h-[340px] w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <ScatterChart margin={{ top: 10, right: 24, bottom: 20, left: 10 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e7e5e4" />
                        <XAxis type="number" dataKey="x" name="max-context peak VRAM" tick={{ fontSize: 11 }} tickFormatter={(v) => `${Math.round(Number(v))}`} label={{ value: "peak VRAM at max context (MB)", position: "insideBottom", offset: -8, fontSize: 11 }} />
                        <YAxis type="number" dataKey="y" name="quality" tick={{ fontSize: 11 }} tickFormatter={(v) => mainMetric === "subjective" ? String(Math.round(Number(v))) : Number(v).toFixed(2)} label={{ value: mainMetric === "subjective" ? "Elo" : "accuracy", angle: -90, position: "insideLeft", fontSize: 11 }} />
                        <Tooltip
                          formatter={(value: unknown) => Number(value).toFixed(2)}
                          content={({ active, payload }) => {
                            if (!active || !payload?.length) return null;
                            const p = payload[0].payload as (typeof chartData)[number];
                            return (
                              <div className="rounded-lg border border-stone-200 bg-white p-2.5 text-xs shadow-lg">
                                <div className="font-semibold">{p.recipe.name}</div>
                                <div className="text-stone-500">{p.recipe.engine} · {p.recipe.model?.quant}</div>
                                <div className="mt-1">peak VRAM: {p.x.toFixed(0)} MB</div>
                                <div>quality: {p.y.toFixed(mainMetric === "subjective" ? 0 : 3)} ± {p.quality_se.toFixed(mainMetric === "subjective" ? 0 : 3)}</div>
                                {p.throughput && (
                                  <div className="text-stone-500">
                                    {p.throughput.decode_tps != null ? `decode ${fmtNumber(p.throughput.decode_tps, 1)} t/s` : ""}
                                    {p.throughput.decode_tps != null && p.throughput.prefill_tps != null ? " · " : ""}
                                    {p.throughput.prefill_tps != null ? `prefill ${fmtNumber(p.throughput.prefill_tps, 1)} t/s` : ""}
                                    {p.throughput.decode_tokens != null ? ` (${fmtNumber(p.throughput.decode_tokens, 0)} decode tokens)` : ""}
                                  </div>
                                )}
                                {p.frontier && <div className="mt-1 font-medium text-emerald-700">Pareto frontier</div>}
                              </div>
                            );
                          }}
                        />
                        <Scatter data={chartData}>
                          {chartData.map((p) => (
                            <Cell key={p.id} fill={p.frontier ? "#047857" : "#a8a29e"} />
                          ))}
                        </Scatter>
                      </ScatterChart>
                    </ResponsiveContainer>
                  </div>
                  {excluded > 0 && <div className="mt-1 text-xs text-stone-500">{excluded} recipe(s) omitted from chart due to missing max-context VRAM measurement.</div>}
                </Card>
              ) : <Card className="p-4 text-sm text-stone-500">No recipes with a max-context VRAM measurement and a quality score yet.</Card>}
              <Card className="mt-4 overflow-hidden">
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="bg-stone-50 text-left text-[11px] uppercase tracking-wide text-stone-500">
                      <tr>
                        <th className="px-4 py-2">Recipe</th>
                        <th className="px-4 py-2">Peak VRAM</th>
                        <th className="px-4 py-2">Quality</th>
                        <th className="px-4 py-2">Decode tok/s</th>
                        <th className="px-4 py-2">Prefill tok/s</th>
                        <th className="px-4 py-2">Max ctx</th>
                        <th className="px-4 py-2">Engine / quant / bpw</th>
                        <th className="px-4 py-2">Pareto</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-stone-100">
                      {data.pareto.map((p) => (
                        <tr key={p.id} className={p.frontier ? "bg-emerald-50/60" : ""}>
                          <td className="px-4 py-2"><Link className="font-medium text-emerald-800" to={`/recipes/${p.id}`}>{p.recipe.name}</Link></td>
                          <td className="px-4 py-2">{p.x === null ? "—" : `${fmtNumber(p.x, 0)} MB`}</td>
                          <td className="px-4 py-2">{p.quality_kind === "elo" ? `${fmtNumber(p.y, 0)} ± ${fmtNumber(p.quality_se, 0)}` : `${p.y.toFixed(3)} ± ${p.quality_se.toFixed(3)}`}</td>
                          <td className="px-4 py-2"><ThroughputCell throughput={p.throughput} field="decode_tps" /></td>
                          <td className="px-4 py-2"><ThroughputCell throughput={p.throughput} field="prefill_tps" /></td>
                          <td className="px-4 py-2">{fmtContext(p.max_context)}</td>
                          <td className="px-4 py-2 text-xs text-stone-500">{p.recipe.engine} · {p.recipe.model?.quant || "no quant"}{p.recipe.model?.bpw != null ? ` · ${fmtNumber(p.recipe.model.bpw, 2)} bpw` : ""}</td>
                          <td className="px-4 py-2">{p.frontier && <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">frontier</span>}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>
            </>
          )}
        </>
      )}
    </div>
  );
}
