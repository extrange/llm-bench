import { useEffect, useMemo, useRef, useState } from "react";
import { Brain, CheckCircle2, ChevronDown, Loader2, Terminal, XCircle } from "lucide-react";
import type { EventRow, Trial } from "../types";
import { fmtDate } from "../lib";
import { Card, EmptyState, StatusBadge } from "./ui";

interface Group {
  requestId: string;
  trialId: number | null;
  model: string;
  reasoning: string;
  content: string;
  tool: string;
  startedAt: string | null;
  firstId: number;
  lastId: number;
  started: boolean;
  finished: boolean;
  error: string;
  statusCode: number | null;
  usage: unknown;
  timings: unknown;
}

interface Section {
  key: string;
  trialId: number | null;
  groups: Group[];
}

export function buildGenerationGroups(events: EventRow[]): Group[] {
  const map = new Map<string, Group>();
  for (const ev of events) {
    const requestId = ev.request_id || `trial-${ev.trial_id ?? "x"}-${ev.id}`;
    let group = map.get(requestId);
    if (!group) {
      group = {
        requestId,
        trialId: ev.trial_id,
        model: "",
        reasoning: "",
        content: "",
        tool: "",
        startedAt: ev.created_at,
        firstId: ev.id,
        lastId: ev.id,
        started: false,
        finished: false,
        error: "",
        statusCode: null,
        usage: null,
        timings: null,
      };
      map.set(requestId, group);
    }
    group.lastId = Math.max(group.lastId, ev.id);
    const data = ev.data || {};
    const text = typeof data.text === "string" ? data.text : "";
    if (ev.kind === "model.request_started") {
      group.started = true;
      if (typeof data.model === "string") group.model = data.model;
      if (!group.startedAt) group.startedAt = ev.created_at;
    } else if (ev.kind === "model.reasoning") {
      group.reasoning += text;
    } else if (ev.kind === "model.content") {
      group.content += text;
    } else if (ev.kind === "model.tool_call") {
      group.tool += (group.tool ? "\n" : "") + text;
    } else if (ev.kind === "model.request_finished") {
      group.finished = true;
      if (typeof data.status === "number") group.statusCode = data.status;
      if (data.usage) group.usage = data.usage;
      if (data.timings) group.timings = data.timings;
      if (typeof data.error === "string" && data.error) group.error = data.error;
    } else if (ev.kind === "model.error") {
      group.error = text || group.error || "model error";
    }
  }
  // Oldest first, matching chronological execution order.
  return [...map.values()].sort((a, b) => a.firstId - b.firstId);
}

function GroupCard({ group, requestNumber }: { group: Group; requestNumber: number }) {
  const live = group.started && !group.finished && !group.error;
  const [open, setOpen] = useState(true);
  const bodyRef = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true);

  useEffect(() => {
    const el = bodyRef.current;
    if (live && stickToBottom.current && el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [live, group.reasoning.length, group.content.length, group.tool.length]);

  const onBodyScroll = () => {
    const el = bodyRef.current;
    if (!el) return;
    stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 32;
  };

  const hasBody = group.reasoning || group.content || group.tool || group.error;
  return (
    <div className={`rounded-lg border bg-white ${live ? "border-emerald-300 shadow-[0_0_0_1px_rgba(16,185,129,0.08)]" : "border-stone-200"}`}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs"
      >
        {live ? (
          <Loader2 size={14} className="shrink-0 animate-spin text-emerald-600" />
        ) : group.error ? (
          <XCircle size={14} className="shrink-0 text-rose-600" />
        ) : (
          <CheckCircle2 size={14} className="shrink-0 text-stone-400" />
        )}
        <span className="font-medium text-stone-700">Request {requestNumber}</span>
        <span className="font-mono text-[11px] text-stone-400">{group.requestId}</span>
        {group.model && <span className="rounded bg-stone-100 px-1.5 py-0.5 font-mono text-[10px] text-stone-500">{group.model}</span>}
        <span className="ml-auto shrink-0 text-[11px] text-stone-400">
          {live ? "streaming…" : group.error ? "error" : group.startedAt ? fmtDate(group.startedAt) : "waiting"}
        </span>
        <ChevronDown size={14} className={`shrink-0 text-stone-400 transition ${open ? "rotate-180" : ""}`} />
      </button>
      {open && (
        <div ref={bodyRef} onScroll={onBodyScroll} className="max-h-[28rem] space-y-3 overflow-auto border-t border-stone-100 px-3 py-3">
          {!hasBody && <div className="text-xs text-stone-400">{live ? "Waiting for tokens…" : "No output captured."}</div>}
          {group.reasoning && (
            <div>
              <div className="mb-1 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-violet-700">
                <Brain size={12} /> Thinking
              </div>
              <div className="mono whitespace-pre-wrap break-words rounded-md bg-violet-50/60 px-3 py-2 text-xs leading-relaxed text-stone-700">
                {group.reasoning}
                {live && !group.content && <span className="streaming-cursor" />}
              </div>
            </div>
          )}
          {group.tool && (
            <div>
              <div className="mb-1 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-amber-700">
                <Terminal size={12} /> Tool calls
              </div>
              <pre className="mono whitespace-pre-wrap break-words rounded-md bg-amber-50/70 px-3 py-2 text-xs text-stone-700">{group.tool}</pre>
            </div>
          )}
          {group.content && (
            <div>
              <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-emerald-700">Generation</div>
              <div className="mono whitespace-pre-wrap break-words rounded-md bg-stone-50 px-3 py-2 text-xs leading-relaxed text-stone-800">
                {group.content}
                {live && <span className="streaming-cursor" />}
              </div>
            </div>
          )}
          {group.error && (
            <div className="rounded-md bg-rose-50 px-3 py-2 text-xs text-rose-700">{group.error}</div>
          )}
          {Boolean(group.usage || group.timings) && (
            <details className="text-[11px] text-stone-500">
              <summary className="cursor-pointer select-none">Usage / timings</summary>
              <pre className="mono mt-1 overflow-auto rounded bg-stone-50 p-2 text-[10px] text-stone-600">
                {JSON.stringify({ usage: group.usage, timings: group.timings }, null, 2)}
              </pre>
            </details>
          )}
        </div>
      )}
    </div>
  );
}

function TrialSection({
  section,
  trials,
}: {
  section: Section;
  trials: Trial[];
}) {
  const trial = trials.find((t) => t.id === section.trialId);
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 px-1 text-xs">
        <span className="font-semibold text-stone-800">{trial?.task?.slug || (section.trialId === null ? "Unknown task" : `Trial #${section.trialId}`)}</span>
        {trial?.task?.name && <span className="text-stone-500">{trial.task.name}</span>}
        {trial && (
          <>
            <span className="text-stone-400">·</span>
            <span className="text-stone-500">Attempt {trial.attempt_index + 1} · Trial #{trial.id}</span>
            <StatusBadge status={trial.status} />
          </>
        )}
        <span className="ml-auto text-stone-400">{section.groups.length} request(s)</span>
      </div>
      {section.groups.map((group, idx) => (
        <GroupCard key={group.requestId} group={group} requestNumber={idx + 1} />
      ))}
    </div>
  );
}

export default function GenerationStream({
  events,
  trials,
  selectedTrialId,
  onTrialChange,
  connected,
}: {
  events: EventRow[];
  trials: Trial[];
  selectedTrialId: number | null;
  onTrialChange: (id: number | null) => void;
  connected: boolean;
}) {
  const groups = useMemo(() => buildGenerationGroups(events), [events]);
  const filtered = useMemo(
    () => (selectedTrialId === null ? groups : groups.filter((g) => g.trialId === selectedTrialId)),
    [groups, selectedTrialId],
  );
  const sections = useMemo(() => {
    const map = new Map<string, Section>();
    for (const group of filtered) {
      const key = group.trialId === null ? "unknown" : String(group.trialId);
      let section = map.get(key);
      if (!section) {
        section = { key, trialId: group.trialId, groups: [] };
        map.set(key, section);
      }
      section.groups.push(group);
    }
    return [...map.values()];
  }, [filtered]);
  const liveCount = filtered.filter((g) => g.started && !g.finished && !g.error).length;
  const listRef = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true);
  const lastGroupId = filtered.length ? filtered[filtered.length - 1].lastId : 0;

  useEffect(() => {
    stickToBottom.current = true;
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [selectedTrialId]);

  useEffect(() => {
    const el = listRef.current;
    if (stickToBottom.current && el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [filtered.length, lastGroupId]);

  const onListScroll = () => {
    const el = listRef.current;
    if (!el) return;
    stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 48;
  };

  return (
    <Card className="flex flex-col overflow-hidden">
      <div className="flex flex-wrap items-center gap-3 border-b border-stone-200 px-4 py-3">
        <div className="text-sm font-semibold">Model generations & thinking</div>
        <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${connected ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-700"}`}>
          {connected ? "live" : "reconnecting"}
        </span>
        {liveCount > 0 && <span className="text-xs text-emerald-700">{liveCount} streaming</span>}
        <div className="ml-auto flex items-center gap-2">
          <span className="text-xs text-stone-500">{filtered.length} request(s)</span>
          <select
            value={selectedTrialId ?? ""}
            onChange={(e) => onTrialChange(e.target.value ? Number(e.target.value) : null)}
            className="rounded-md border border-stone-300 bg-white px-2 py-1 text-xs"
          >
            <option value="">All trials</option>
            {trials.map((t) => (
              <option key={t.id} value={t.id}>
                {t.task?.slug || `task ${t.id}`} · attempt {t.attempt_index + 1}
              </option>
            ))}
          </select>
        </div>
      </div>
      {filtered.length === 0 ? (
        <div className="p-6 text-sm text-stone-500">
          No model output yet. During a run, reasoning and generated text will stream here for each request.
        </div>
      ) : (
        <div ref={listRef} onScroll={onListScroll} className="max-h-[42rem] space-y-4 overflow-auto bg-stone-50/50 p-3">
          {sections.map((section) => (
            <TrialSection key={section.key} section={section} trials={trials} />
          ))}
        </div>
      )}
    </Card>
  );
}

export function GenerationEmpty() {
  return <EmptyState title="No model generations yet" />;
}
