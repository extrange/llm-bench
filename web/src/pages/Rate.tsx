import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getRateNext, getSuites, submitRating } from "../api";
import { Maximize2, X } from "lucide-react";
import { Card, ErrorBox, PageHeader, Spinner } from "../components/ui";

export default function Rate() {
  const queryClient = useQueryClient();
  const [suiteId, setSuiteId] = useState<number | undefined>(undefined);
  const [counter, setCounter] = useState(0);
  const [comment, setComment] = useState("");
  const [error, setError] = useState("");
  const [fullscreenSide, setFullscreenSide] = useState<"left" | "right" | null>(null);
  const suites = useQuery({ queryKey: ["suites"], queryFn: getSuites });
  const candidate = useQuery({
    queryKey: ["rate-next", suiteId ?? "all", counter],
    queryFn: () => getRateNext(suiteId),
  });
  const rate = useMutation({
    mutationFn: submitRating,
    onSuccess: () => {
      setComment("");
      setError("");
      setCounter((c) => c + 1);
      void queryClient.invalidateQueries();
    },
    onError: (err) => setError((err as Error).message),
  });

  const submit = (outcome: string) => {
    const data = candidate.data;
    if (!data || data.empty || !data.left || !data.right) return;
    rate.mutate({
      left_submission_id: data.left.id,
      right_submission_id: data.right.id,
      outcome,
      comment,
    });
  };

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === "Escape" && fullscreenSide) {
        setFullscreenSide(null);
        return;
      }
      if (fullscreenSide) return;
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;
      if (rate.isPending || candidate.data?.empty) return;
      if (e.key === "1") submit("left");
      else if (e.key === "2") submit("right");
      else if (e.key.toLowerCase() === "t") submit("tie");
      else if (e.key.toLowerCase() === "b") submit("both_bad");
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  });

  const data = candidate.data;
  const fullscreenSub = data && !data.empty
    ? (fullscreenSide === "left" ? data.left : fullscreenSide === "right" ? data.right : null)
    : null;
  const currentSuite = suites.data?.suites.find((s) => s.is_current) ?? suites.data?.suites[0];
  const selectedSuite = suiteId ?? currentSuite?.id;
  return (
    <div>
      <PageHeader
        title="Blind compare"
        subtitle="Two submissions for the same task from different recipes. Identities are hidden; sides are randomized."
        actions={
          <select value={selectedSuite ?? ""} onChange={(e) => { setSuiteId(e.target.value ? Number(e.target.value) : undefined); setCounter((c) => c + 1); }} className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm">
            {(suites.data?.suites || []).map((s) => <option key={s.id} value={s.id}>{s.label}{s.is_current ? " (current)" : ""}</option>)}
          </select>
        }
      />
      {candidate.isLoading ? <Spinner label="Picking a comparison…" /> : candidate.isError ? <ErrorBox error={candidate.error} /> : !data || data.empty ? (
        <Card className="p-8 text-center">
          <div className="text-base font-medium">Nothing to compare yet</div>
          <div className="mt-1 text-sm text-stone-500">Complete some runs with static artifacts, or you may have rated every available pair for this filter.</div>
        </Card>
      ) : (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-stone-500">
            <span className="font-medium text-stone-700">{data.suite?.label}</span>
            <span>· task <code className="rounded bg-stone-200 px-1.5 py-0.5">{data.task?.slug}</code></span>
            <span className="ml-auto">keys: 1 = A better · 2 = B better · T = tie · B = both bad</span>
          </div>
          <Card className="mb-4 p-4">
            <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-stone-500">Task prompt</div>
            <div className="whitespace-pre-wrap text-sm leading-relaxed text-stone-800">{data.task?.prompt}</div>
          </Card>
          <div className="grid gap-4 lg:grid-cols-2">
            {[{ key: "A", sub: data.left }, { key: "B", sub: data.right }].map(({ key, sub }) => (
              <Card key={key} className="overflow-hidden">
                <div className="flex items-center justify-between border-b border-stone-200 bg-stone-50 px-4 py-2">
                  <span className="text-sm font-semibold">Option {key}</span>
                  {sub && (
                    <button
                      type="button"
                      onClick={() => setFullscreenSide(key === "A" ? "left" : "right")}
                      className="inline-flex items-center gap-1 rounded-md border border-stone-300 bg-white px-2 py-1 text-[11px] font-medium text-stone-600 hover:bg-stone-100"
                    >
                      <Maximize2 size={12} /> Full screen
                    </button>
                  )}
                </div>
                {sub && (
                  <>
                    <iframe
                      title={`Candidate ${key}`}
                      src={sub.artifact_url}
                      sandbox={data.separate_artifact_origin ? "allow-scripts allow-forms allow-same-origin" : "allow-scripts allow-forms"}
                      referrerPolicy="no-referrer"
                      className="h-[620px] w-full border-0 bg-white"
                    />
                    {sub.screenshots.length > 0 && (
                      <details className="border-t border-stone-200 bg-stone-50/60 px-4 py-2 text-xs">
                        <summary className="cursor-pointer text-stone-500">Static screenshots</summary>
                        <div className="mt-2 grid gap-2 sm:grid-cols-2">
                          {sub.screenshots.map((shot) => (
                            <a key={shot.name} href={shot.url} target="_blank" rel="noreferrer">
                              <img src={shot.url} alt={shot.name} className="w-full rounded-md border border-stone-200" />
                            </a>
                          ))}
                        </div>
                      </details>
                    )}
                  </>
                )}
              </Card>
            ))}
          </div>
          <Card className="mt-4 p-4">
            {error && <div className="mb-3"><ErrorBox error={error} /></div>}
            <div className="flex flex-wrap gap-2">
              <button disabled={rate.isPending} onClick={() => submit("left")} className="rounded-lg bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60">A is better</button>
              <button disabled={rate.isPending} onClick={() => submit("right")} className="rounded-lg bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60">B is better</button>
              <button disabled={rate.isPending} onClick={() => submit("tie")} className="rounded-lg border border-stone-300 bg-white px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50 disabled:opacity-60">Tie</button>
              <button disabled={rate.isPending} onClick={() => submit("both_bad")} className="rounded-lg border border-stone-300 bg-white px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50 disabled:opacity-60">Both bad</button>
            </div>
            <textarea
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              placeholder="Optional comment — notable failure or reason"
              rows={2}
              className="mt-3 w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm"
            />
            <p className="mt-2 text-xs text-stone-500">Prefer comparisons that actually differentiate; use tie when equivalent and both-bad when neither satisfies the task.</p>
          </Card>
          {fullscreenSide && fullscreenSub && (
            <div className="fixed inset-0 z-[60] flex flex-col bg-stone-950/95">
              <div className="flex items-center gap-3 border-b border-stone-800 bg-stone-900 px-4 py-2 text-sm text-white">
                <span className="font-semibold">Option {fullscreenSide === "left" ? "A" : "B"} — full screen</span>
                <span className="font-mono text-xs text-stone-400">{data.task?.slug}</span>
                <span className="ml-auto hidden text-xs text-stone-400 sm:inline">Press Esc to close</span>
                <button
                  type="button"
                  onClick={() => setFullscreenSide(null)}
                  className="inline-flex items-center gap-1 rounded-md border border-stone-600 bg-stone-800 px-2.5 py-1 text-xs font-medium text-stone-100 hover:bg-stone-700"
                >
                  <X size={14} /> Close
                </button>
              </div>
              <iframe
                title={`Option ${fullscreenSide === "left" ? "A" : "B"} full screen`}
                src={fullscreenSub.artifact_url}
                sandbox={data.separate_artifact_origin ? "allow-scripts allow-forms allow-same-origin" : "allow-scripts allow-forms"}
                referrerPolicy="no-referrer"
                className="min-h-0 w-full flex-1 border-0 bg-white"
              />
            </div>
          )}
        </>
      )}
    </div>
  );
}
