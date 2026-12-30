import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { getSuites } from "../api";
import { Card, ErrorBox, PageHeader, Pill, Spinner } from "../components/ui";
import { fmtDate } from "../lib";

export default function Suites() {
  const query = useQuery({ queryKey: ["suites"], queryFn: getSuites });
  return (
    <div>
      <PageHeader
        title="Benchmark suite"
        subtitle="Immutable versions of the benchmark task set. Create a new version by selecting tasks and adding new ones; shared task revisions reuse existing results."
        actions={
          <Link to="/suites/new" className="inline-flex items-center gap-1.5 rounded-lg bg-stone-900 px-3 py-2 text-sm font-medium text-white hover:bg-stone-800">
            <Plus size={15} /> New version
          </Link>
        }
      />
      {query.isLoading ? <Spinner /> : query.isError ? <ErrorBox error={query.error} /> : (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {query.data!.suites.map((s) => (
            <Link key={s.id} to={`/suites/${s.id}`}>
              <Card className="h-full p-4 transition hover:border-stone-300 hover:shadow-sm">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="text-base font-semibold">{s.label}</span>
                    {s.is_current && <Pill tone="ok">current</Pill>}
                  </div>
                  <Pill tone="neutral">{s.runner_type}</Pill>
                </div>
                <div className="mt-2 text-sm text-stone-500">{s.description || "No description"}</div>
                <div className="mt-3 flex flex-wrap gap-1.5 text-xs text-stone-500">
                  <span>{s.task_count} task(s)</span>
                  {Object.entries(s.task_types).map(([kind, n]) => (
                    <span key={kind} className="rounded bg-stone-100 px-1.5 py-0.5 text-stone-600">{n} {kind}</span>
                  ))}
                </div>
                <div className="mt-3 text-xs text-stone-400">{fmtDate(s.created_at)}</div>
              </Card>
            </Link>
          ))}
          {query.data!.suites.length === 0 && <div className="col-span-full rounded-xl border border-dashed border-stone-300 p-8 text-center text-sm text-stone-500">No suite versions yet.</div>}
        </div>
      )}
    </div>
  );
}
