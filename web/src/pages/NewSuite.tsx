import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, Pencil, Plus, Trash2, X } from "lucide-react";
import { createSuiteVersion, getSuite, getSuites, getTasks } from "../api";
import { Card, ErrorBox, PageHeader, Pill, Spinner } from "../components/ui";
import { slugify } from "../lib";
import type { TaskCoverage, TaskSummary } from "../types";

interface BuilderTask {
  uid: string;
  task_id?: number;
  based_on_task_id?: number;
  task_key?: string;
  revision?: number;
  slug: string;
  name: string;
  prompt: string;
  runner_type: string;
  config: Record<string, unknown>;
  coverage?: TaskCoverage;
  state: "existing" | "new" | "edited";
}

function CoverageLine({ coverage }: { coverage?: TaskCoverage }) {
  if (!coverage) return <span className="text-[11px] text-stone-400">No reused results yet</span>;
  return (
    <span className="text-[11px] text-stone-500">
      {coverage.recipes} recipe(s) · {coverage.trials} trial(s) · {coverage.ratings} rating(s)
    </span>
  );
}

export default function NewSuite() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [params] = useSearchParams();
  const fromParam = params.get("from") ? Number(params.get("from")) : null;

  const suitesQuery = useQuery({ queryKey: ["suites"], queryFn: getSuites });
  const libraryQuery = useQuery({ queryKey: ["tasks"], queryFn: getTasks });

  const [baseId, setBaseId] = useState<number | null>(fromParam);
  useEffect(() => {
    if (baseId === null && suitesQuery.data) {
      const current = suitesQuery.data.suites.find((s) => s.is_current) ?? suitesQuery.data.suites[0];
      if (current) setBaseId(current.id);
    }
  }, [baseId, suitesQuery.data]);

  const baseQuery = useQuery({
    queryKey: ["suite", baseId],
    queryFn: () => getSuite(baseId!),
    enabled: !!baseId,
  });

  const [description, setDescription] = useState("");
  const [manifestText, setManifestText] = useState("{}");
  const [selected, setSelected] = useState<BuilderTask[]>([]);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [search, setSearch] = useState("");
  const [runnerFilter, setRunnerFilter] = useState("");
  const [pickedLibraryIds, setPickedLibraryIds] = useState<Set<number>>(new Set());
  const [error, setError] = useState("");
  const loadedBase = useRef<number | null>(null);

  const [showNewForm, setShowNewForm] = useState(false);
  const [newName, setNewName] = useState("");
  const [newSlug, setNewSlug] = useState("");
  const [newPrompt, setNewPrompt] = useState("");
  const [newRunner, setNewRunner] = useState("agentic");
  const [newConfig, setNewConfig] = useState("{}");
  const [newError, setNewError] = useState("");

  const [editingUid, setEditingUid] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [editSlug, setEditSlug] = useState("");
  const [editPrompt, setEditPrompt] = useState("");
  const [editRunner, setEditRunner] = useState("agentic");
  const [editConfig, setEditConfig] = useState("{}");
  const [editError, setEditError] = useState("");

  useEffect(() => {
    const suite = baseQuery.data;
    if (!suite || loadedBase.current === suite.id) return;
    loadedBase.current = suite.id;
    setDescription(suite.description);
    setManifestText(JSON.stringify(suite.manifest ?? {}, null, 2));
    setSelected(
      suite.tasks.map((t) => ({
        uid: `task-${t.id}`,
        task_id: t.id,
        task_key: t.task_key,
        revision: t.revision,
        slug: t.slug,
        name: t.name,
        prompt: t.prompt || "",
        runner_type: t.runner_type,
        config: (t.config as Record<string, unknown>) || {},
        coverage: t.coverage,
        state: "existing" as const,
      })),
    );
    setPickedLibraryIds(new Set());
    setError("");
  }, [baseQuery.data]);

  const createMutation = useMutation({
    mutationFn: createSuiteVersion,
    onSuccess: (suite) => {
      void queryClient.invalidateQueries();
      navigate(`/suites/${suite.id}`);
    },
  });

  const selectedKeys = useMemo(
    () => new Set(selected.map((t) => t.task_key).filter(Boolean) as string[]),
    [selected],
  );

  const library = libraryQuery.data?.tasks || [];
  const filteredLibrary = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return library.filter((t) => {
      if (selectedKeys.has(t.task_key)) return false;
      if (runnerFilter && t.runner_type !== runnerFilter) return false;
      if (!needle) return true;
      return (
        t.name.toLowerCase().includes(needle) ||
        t.slug.toLowerCase().includes(needle) ||
        (t.prompt || "").toLowerCase().includes(needle)
      );
    });
  }, [library, search, runnerFilter, selectedKeys]);

  const maxVersion = Math.max(0, ...(suitesQuery.data?.suites || []).map((s) => s.version));
  const nextVersionLabel = `v0.${maxVersion + 1}`;

  const addLibraryTasks = (tasks: TaskSummary[]) => {
    setSelected((prev) => {
      const keys = new Set(prev.map((t) => t.task_key).filter(Boolean) as string[]);
      const additions: BuilderTask[] = [];
      for (const t of tasks) {
        if (keys.has(t.task_key)) continue;
        keys.add(t.task_key);
        additions.push({
          uid: `task-${t.id}`,
          task_id: t.id,
          task_key: t.task_key,
          revision: t.revision,
          slug: t.slug,
          name: t.name,
          prompt: t.prompt || "",
          runner_type: t.runner_type,
          config: (t.config as Record<string, unknown>) || {},
          coverage: t.coverage,
          state: "existing",
        });
      }
      return [...prev, ...additions];
    });
  };

  const togglePicked = (id: number) => {
    setPickedLibraryIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const pickedTasks = useMemo(
    () => library.filter((t) => pickedLibraryIds.has(t.id) && !selectedKeys.has(t.task_key)),
    [library, pickedLibraryIds, selectedKeys],
  );
  const allShownPicked = filteredLibrary.length > 0 && filteredLibrary.every((t) => pickedLibraryIds.has(t.id));
  const togglePickAllShown = () => {
    setPickedLibraryIds((prev) => {
      const next = new Set(prev);
      if (allShownPicked) {
        for (const t of filteredLibrary) next.delete(t.id);
      } else {
        for (const t of filteredLibrary) next.add(t.id);
      }
      return next;
    });
  };
  const addPickedTasks = () => {
    if (pickedTasks.length === 0) return;
    addLibraryTasks(pickedTasks);
    setPickedLibraryIds(new Set());
  };

  const addNewTask = (e?: React.FormEvent) => {
    e?.preventDefault();
    setNewError("");
    const prompt = newPrompt.trim();
    if (!prompt) {
      setNewError("Task prompt is required.");
      return;
    }
    let config: Record<string, unknown> = {};
    try {
      const parsed = JSON.parse(newConfig || "{}");
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        setNewError("Config must be a JSON object.");
        return;
      }
      config = parsed as Record<string, unknown>;
    } catch (err) {
      setNewError(`Invalid config JSON: ${(err as Error).message}`);
      return;
    }
    const name = newName.trim() || prompt.split("\n")[0].trim().slice(0, 80) || "Untitled task";
    setSelected((prev) => [
      ...prev,
      {
        uid: `new-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        task_key: newSlug.trim() ? slugify(newSlug.trim()) : undefined,
        slug: newSlug.trim() ? slugify(newSlug.trim()) : "",
        name,
        prompt,
        runner_type: newRunner,
        config,
        state: "new",
      },
    ]);
    setNewName("");
    setNewSlug("");
    setNewPrompt("");
    setNewConfig("{}");
    setNewRunner("agentic");
    setShowNewForm(false);
  };

  const removeSelected = (uid: string) => setSelected((prev) => prev.filter((t) => t.uid !== uid));

  const openEdit = (task: BuilderTask) => {
    if (task.runner_type === "arc" && task.state === "existing") return;
    setEditingUid(task.uid);
    setEditName(task.name);
    setEditSlug(task.slug);
    setEditPrompt(task.prompt);
    setEditRunner(task.runner_type);
    setEditConfig(JSON.stringify(task.config ?? {}, null, 2));
    setEditError("");
  };

  const saveEdit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingUid) return;
    setEditError("");
    const prompt = editPrompt.trim();
    if (!prompt) {
      setEditError("Task prompt is required.");
      return;
    }
    let config: Record<string, unknown> = {};
    try {
      const parsed = JSON.parse(editConfig || "{}");
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        setEditError("Config must be a JSON object.");
        return;
      }
      config = parsed as Record<string, unknown>;
    } catch (err) {
      setEditError(`Invalid config JSON: ${(err as Error).message}`);
      return;
    }
    setSelected((prev) =>
      prev.map((task) => {
        if (task.uid !== editingUid) return task;
        const name = editName.trim() || prompt.split("\n")[0].trim().slice(0, 80) || task.slug;
        if (task.state === "new") {
          return { ...task, name, slug: editSlug.trim() ? slugify(editSlug.trim()) : "", prompt, runner_type: editRunner, config };
        }
        return {
          ...task,
          task_id: undefined,
          based_on_task_id: task.task_id ?? task.based_on_task_id,
          revision: undefined,
          slug: editSlug.trim() || task.slug,
          name,
          prompt,
          runner_type: editRunner,
          config,
          coverage: undefined,
          state: "edited",
        };
      }),
    );
    setEditingUid(null);
  };

  const publish = (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    if (selected.length === 0) {
      setError("Add at least one task to create a suite version.");
      return;
    }
    let manifest: Record<string, unknown>;
    try {
      const parsed = JSON.parse(manifestText || "{}");
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        setError("Manifest must be a JSON object.");
        return;
      }
      manifest = parsed as Record<string, unknown>;
    } catch (err) {
      setError(`Invalid manifest JSON: ${(err as Error).message}`);
      return;
    }
    createMutation.mutate({
      description,
      manifest,
      tasks: selected.map((t) => {
        if (t.state === "existing" && t.task_id) return { task_id: t.task_id };
        if (t.state === "edited" && t.based_on_task_id) {
          return {
            based_on_task_id: t.based_on_task_id,
            slug: t.slug,
            name: t.name,
            prompt: t.prompt,
            runner_type: t.runner_type,
            config: t.config,
          };
        }
        return {
          slug: t.slug,
          name: t.name,
          prompt: t.prompt,
          runner_type: t.runner_type,
          config: t.config,
        };
      }),
    });
  };

  if (suitesQuery.isLoading || libraryQuery.isLoading) return <Spinner label="Loading suite builder…" />;
  if (suitesQuery.isError) return <ErrorBox error={suitesQuery.error} />;
  if (libraryQuery.isError) return <ErrorBox error={libraryQuery.error} />;
  if (baseId && baseQuery.isLoading) return <Spinner label="Loading base suite…" />;
  if (baseId && baseQuery.isError) return <ErrorBox error={baseQuery.error} />;
  if (!baseQuery.data) return <Spinner label="Loading suite builder…" />;
  const base = baseQuery.data;
  const editingTask = selected.find((t) => t.uid === editingUid) || null;

  return (
    <div className="mx-auto min-w-0 max-w-5xl">
      <PageHeader
        title={`New suite version · ${nextVersionLabel}`}
        subtitle={`Starts from ${base.label}. Published versions stay immutable; shared task revisions reuse existing trials and ratings.`}
        actions={<Link to={`/suites/${base.id}`} className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50">Cancel</Link>}
      />

      <Card className="mb-4 min-w-0 p-5">
        <div className="grid min-w-0 gap-3 md:grid-cols-[14rem_1fr]">
          <label className="grid min-w-0 content-start gap-1 text-xs font-medium text-stone-700">
            Start from version
            <select
              value={baseId ?? ""}
              onChange={(e) => {
                const id = Number(e.target.value);
                loadedBase.current = null;
                setBaseId(id);
                setSelected([]);
                setError("");
              }}
              className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm font-normal"
            >
              {(suitesQuery.data?.suites || []).map((s) => (
                <option key={s.id} value={s.id}>{s.label}{s.is_current ? " (current)" : ""} · {s.task_count} tasks</option>
              ))}
            </select>
          </label>
          <label className="grid min-w-0 gap-1 text-xs font-medium text-stone-700">
            Description
            <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What changed in this version?" className="w-full min-w-0 rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm font-normal" />
          </label>
        </div>
        <details className="mt-3 rounded-lg border border-stone-200 bg-stone-50/40 px-3 py-2 text-xs">
          <summary className="flex cursor-pointer items-center gap-1.5 font-medium text-stone-600"><ChevronDown size={13} /> Manifest JSON (advanced)</summary>
          <textarea value={manifestText} onChange={(e) => setManifestText(e.target.value)} rows={8} className="mono mt-3 w-full rounded-lg border border-stone-300 bg-white p-2.5 text-xs" />
        </details>
      </Card>

      <form onSubmit={publish} className="grid min-w-0 gap-4">
        <Card className="min-w-0 p-5">
          <div className="mb-3 flex min-w-0 items-start justify-between gap-2">
            <div className="min-w-0">
              <div className="text-sm font-semibold">Tasks in {nextVersionLabel} ({selected.length})</div>
              <div className="mt-0.5 break-words text-xs text-stone-500">Unchanged tasks keep their revision and existing results. Editing a task stages a new immutable revision.</div>
            </div>
            <button type="button" onClick={() => setShowNewForm((v) => !v)} className="inline-flex items-center gap-1.5 rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-xs font-medium text-stone-700 hover:bg-stone-50">
              <Plus size={14} /> {showNewForm ? "Close" : "New task"}
            </button>
          </div>
          {showNewForm && (
            <div className="mb-4 rounded-lg border border-stone-200 bg-stone-50/70 p-4">
              <div className="mb-2 text-sm font-semibold">Add a new task</div>
              <div className="grid gap-3">
                <label className="grid gap-1 text-xs font-medium text-stone-700">Prompt<span className="text-rose-600">*</span>
                  <textarea value={newPrompt} onChange={(e) => setNewPrompt(e.target.value)} rows={5} className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm font-normal" placeholder="Describe the task the model should perform…" />
                </label>
                <div className="grid gap-3 sm:grid-cols-3">
                  <label className="grid gap-1 text-xs font-medium text-stone-700">Name (optional)
                    <input value={newName} onChange={(e) => setNewName(e.target.value)} className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm font-normal" placeholder="auto from prompt" />
                  </label>
                  <label className="grid gap-1 text-xs font-medium text-stone-700">Slug (optional)
                    <input value={newSlug} onChange={(e) => setNewSlug(e.target.value)} className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm font-normal" placeholder="auto from name" />
                  </label>
                  <label className="grid gap-1 text-xs font-medium text-stone-700">Runner
                    <select value={newRunner} onChange={(e) => setNewRunner(e.target.value)} className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm font-normal">
                      <option value="agentic">agentic (web task)</option>
                      <option value="arc">arc</option>
                      <option value="simulated">simulated</option>
                    </select>
                  </label>
                </div>
                <label className="grid gap-1 text-xs font-medium text-stone-700">Task config JSON
                  <textarea value={newConfig} onChange={(e) => setNewConfig(e.target.value)} rows={3} className="mono rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-xs font-normal" />
                </label>
                {newError && <ErrorBox error={newError} />}
                <div>
                  <button type="button" onClick={() => addNewTask()} className="rounded-lg bg-stone-900 px-3 py-2 text-sm font-medium text-white hover:bg-stone-800">Add task</button>
                </div>
              </div>
            </div>
          )}
          <div className="divide-y divide-stone-100">
            {selected.map((task, idx) => (
              <div key={task.uid} className="flex items-start gap-3 py-3">
                <div className="w-6 pt-0.5 text-xs text-stone-400">{idx + 1}</div>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-medium text-stone-800">{task.name}</span>
                    <Pill tone={task.runner_type === "arc" ? "info" : "ok"}>{task.runner_type}</Pill>
                    <Pill tone={task.state === "existing" ? "neutral" : task.state === "edited" ? "warn" : "info"}>
                      {task.state === "existing" ? `rev ${task.revision}` : task.state === "edited" ? "new revision (pending)" : "new task (pending)"}
                    </Pill>
                    <span className="font-mono text-[11px] text-stone-500">{task.slug || "(auto slug)"}</span>
                  </div>
                  <div className="mt-1 truncate text-xs text-stone-500">{task.prompt ? task.prompt.replace(/\s+/g, " ").slice(0, 180) : "—"}</div>
                  <div className="mt-1">
                    {task.state === "existing" ? <CoverageLine coverage={task.coverage} /> : <span className="text-[11px] text-amber-700">New task revision — no existing results will be reused.</span>}
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  {!(task.runner_type === "arc" && task.state === "existing") && (
                    <button type="button" onClick={() => openEdit(task)} className="rounded-md border border-stone-300 bg-white p-1.5 text-stone-500 hover:bg-stone-50 hover:text-stone-800" title="Edit (creates a new revision)" aria-label="Edit task"><Pencil size={13} /></button>
                  )}
                  <button type="button" onClick={() => removeSelected(task.uid)} className="rounded-md border border-rose-200 bg-white p-1.5 text-rose-600 hover:bg-rose-50" title="Remove from this version" aria-label="Remove task"><Trash2 size={13} /></button>
                </div>
              </div>
            ))}
            {selected.length === 0 && <div className="py-6 text-center text-sm text-stone-500">No tasks selected. Add tasks from the library below or create a new task.</div>}
          </div>
        </Card>

        <Card className="min-w-0 p-5">
          <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
            <div className="min-w-0">
              <div className="text-sm font-semibold">Task library ({library.length})</div>
              <div className="mt-0.5 text-xs text-stone-500">Latest revision of every task. Existing coverage is reused for the same recipe and revision.</div>
            </div>
            <div className="flex flex-wrap gap-2">
              <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search tasks…" className="w-56 rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm" />
              <select value={runnerFilter} onChange={(e) => setRunnerFilter(e.target.value)} className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm">
                <option value="">All types</option>
                <option value="arc">arc</option>
                <option value="agentic">agentic</option>
                <option value="simulated">simulated</option>
              </select>
            </div>
          </div>
          <div className="mt-3 flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border border-stone-200 bg-stone-50/70 px-3 py-2 text-xs">
            <label className={`flex items-center gap-1.5 ${filteredLibrary.length ? "cursor-pointer text-stone-700" : "text-stone-400"}`}>
              <input
                type="checkbox"
                checked={allShownPicked}
                disabled={filteredLibrary.length === 0}
                onChange={togglePickAllShown}
                className="h-4 w-4 rounded border-stone-300"
              />
              Select all shown ({filteredLibrary.length})
            </label>
            <button
              type="button"
              onClick={addPickedTasks}
              disabled={pickedTasks.length === 0}
              className="rounded-md bg-stone-900 px-2.5 py-1.5 font-medium text-white hover:bg-stone-800 disabled:cursor-not-allowed disabled:opacity-40"
            >
              Add selected{pickedTasks.length ? ` (${pickedTasks.length})` : ""}
            </button>
            {pickedLibraryIds.size > 0 && (
              <button type="button" onClick={() => setPickedLibraryIds(new Set())} className="text-stone-500 hover:text-stone-800">
                Clear selection
              </button>
            )}
            <span className="min-w-0 break-words text-stone-500">Tick tasks across searches and types, then add them together.</span>
          </div>
          <div className="mt-2 max-h-[26rem] divide-y divide-stone-100 overflow-auto rounded-lg border border-stone-200">
            {filteredLibrary.map((t) => {
              const picked = pickedLibraryIds.has(t.id);
              return (
                <div
                  key={t.id}
                  onClick={() => togglePicked(t.id)}
                  className={`flex cursor-pointer items-start gap-3 px-3 py-2.5 ${picked ? "bg-emerald-50/60" : "hover:bg-stone-50"}`}
                >
                  <input
                    type="checkbox"
                    checked={picked}
                    onClick={(e) => e.stopPropagation()}
                    onChange={() => togglePicked(t.id)}
                    aria-label={`Select ${t.name}`}
                    className="mt-1 h-4 w-4 shrink-0 rounded border-stone-300"
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-medium text-stone-800">{t.name}</span>
                      <Pill tone={t.runner_type === "arc" ? "info" : "ok"}>{t.runner_type}</Pill>
                      <span className="text-[11px] text-stone-500">rev {t.revision}</span>
                      <span className="font-mono text-[11px] text-stone-400">{t.slug}</span>
                    </div>
                    <div className="mt-0.5 truncate text-xs text-stone-500">{t.prompt ? t.prompt.replace(/\s+/g, " ").slice(0, 140) : "—"}</div>
                    <div className="mt-1"><CoverageLine coverage={t.coverage} /></div>
                  </div>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      addLibraryTasks([t]);
                      setPickedLibraryIds((prev) => {
                        if (!prev.has(t.id)) return prev;
                        const next = new Set(prev);
                        next.delete(t.id);
                        return next;
                      });
                    }}
                    className="shrink-0 rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-xs font-medium text-stone-700 hover:bg-stone-50"
                  >
                    Add
                  </button>
                </div>
              );
            })}
            {filteredLibrary.length === 0 && <div className="px-3 py-6 text-center text-sm text-stone-500">No matching tasks.</div>}
          </div>
        </Card>

        {error && <ErrorBox error={error} />}
        {createMutation.isError && <ErrorBox error={createMutation.error} />}
        <div className="flex flex-wrap items-center gap-3">
          <button type="submit" disabled={createMutation.isPending} className="rounded-lg bg-stone-900 px-4 py-2 text-sm font-medium text-white hover:bg-stone-800 disabled:opacity-50">
            {createMutation.isPending ? "Publishing…" : `Publish ${nextVersionLabel}`}
          </button>
          <span className="text-xs text-stone-500">Publishing creates an immutable suite version. Runs against this version reuse compatible results automatically.</span>
        </div>
      </form>

      {editingTask && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/40 p-4" onClick={() => setEditingUid(null)}>
          <div className="max-h-[88vh] w-full max-w-2xl overflow-auto rounded-xl bg-white p-5 shadow-xl" onClick={(e) => e.stopPropagation()}>
            <div className="mb-3 flex items-center justify-between">
              <div>
                <div className="text-base font-semibold">Edit task</div>
                <div className="text-xs text-stone-500">
                  {editingTask.state === "existing" ? "Saving creates a new immutable task revision; existing versions keep the old revision and results." : "Update this staged task."}
                </div>
              </div>
              <button type="button" onClick={() => setEditingUid(null)} className="rounded p-1 text-stone-400 hover:bg-stone-100" aria-label="Close edit task"><X size={16} /></button>
            </div>
            <form onSubmit={saveEdit} className="grid gap-3">
              <label className="grid gap-1 text-xs font-medium text-stone-700">Prompt<span className="text-rose-600">*</span>
                <textarea value={editPrompt} onChange={(e) => setEditPrompt(e.target.value)} rows={7} className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm font-normal" />
              </label>
              <div className="grid gap-3 sm:grid-cols-3">
                <label className="grid gap-1 text-xs font-medium text-stone-700">Name
                  <input value={editName} onChange={(e) => setEditName(e.target.value)} className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm font-normal" />
                </label>
                <label className="grid gap-1 text-xs font-medium text-stone-700">Slug
                  <input value={editSlug} onChange={(e) => setEditSlug(e.target.value)} className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm font-normal" />
                </label>
                <label className="grid gap-1 text-xs font-medium text-stone-700">Runner
                  <select value={editRunner} onChange={(e) => setEditRunner(e.target.value)} className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm font-normal">
                    <option value="agentic">agentic</option>
                    <option value="arc">arc</option>
                    <option value="simulated">simulated</option>
                  </select>
                </label>
              </div>
              <label className="grid gap-1 text-xs font-medium text-stone-700">Task config JSON
                <textarea value={editConfig} onChange={(e) => setEditConfig(e.target.value)} rows={4} className="mono rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-xs font-normal" />
              </label>
              {editError && <ErrorBox error={editError} />}
              <div className="flex gap-2">
                <button type="submit" className="rounded-lg bg-stone-900 px-3 py-2 text-sm font-medium text-white hover:bg-stone-800">Save changes</button>
                <button type="button" onClick={() => setEditingUid(null)} className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm text-stone-600">Cancel</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
