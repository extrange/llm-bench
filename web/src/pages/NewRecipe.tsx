import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import CodeMirror from "@uiw/react-codemirror";
import { json } from "@codemirror/lang-json";
import { CheckCircle2, ChevronDown, Link2, TriangleAlert } from "lucide-react";
import {
  createRecipe,
  getModelProviders,
  getRecipe,
  getRecipeSchema,
  inspectRecipeUrl,
  validateRecipe,
} from "../api";
import { Card, ErrorBox, PageHeader, Pill, Spinner } from "../components/ui";
import ModelFamilyIcon from "../components/ModelFamilyIcon";
import { fmtBytes, fmtContext, getPath, resolveProviderFromCatalog, setPath, slugify } from "../lib";
import type { InspectResult, ModelProvider, RecipeField, RecipeModelDraft } from "../types";

const EMPTY_MODEL: RecipeModelDraft = {
  family: "",
  format: "",
  quant: "",
  source_url: "",
  source_revision: "",
  file_path: "",
  file_hash: "",
  file_size_bytes: null,
  params_total_b: null,
  params_active_b: null,
  bpw: null,
  notes: "",
};

const GROUP_LABELS: Record<string, string> = {
  required: "Required",
  model: "Model & context",
  performance: "Performance",
  engine: "Engine",
  sampling: "Sampling",
  speculative: "Speculative decoding",
};

function Field({
  label,
  children,
  hint,
  required,
  error,
  warning,
}: {
  label: string;
  children: React.ReactNode;
  hint?: string;
  required?: boolean;
  error?: string;
  warning?: string;
}) {
  return (
    <label className="grid content-start gap-1 text-xs font-medium text-stone-700">
      <span>
        {label}
        {required && <span className="ml-0.5 text-rose-600">*</span>}
      </span>
      {children}
      {hint && !error && <span className="text-[11px] font-normal text-stone-400">{hint}</span>}
      {error && <span className="text-[11px] font-normal text-rose-700">{error}</span>}
      {!error && warning && <span className="text-[11px] font-normal text-amber-700">{warning}</span>}
    </label>
  );
}

function TextInput({
  value,
  onChange,
  placeholder,
  list,
}: {
  value: unknown;
  onChange: (v: string) => void;
  placeholder?: string;
  list?: string;
}) {
  return (
    <input
      value={value === undefined || value === null ? "" : String(value)}
      onChange={(e) => onChange(e.target.value)}
      placeholder={placeholder}
      list={list}
      className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm font-normal text-stone-800"
    />
  );
}

function NumberInput({
  value,
  onChange,
  onError,
  unit,
}: {
  value: unknown;
  onChange: (v: number | null) => void;
  onError?: (message: string | null) => void;
  unit?: string;
}) {
  const [text, setText] = useState(value === undefined || value === null || value === "" ? "" : String(value));
  useEffect(() => {
    const current = text.trim() === "" ? null : Number(text);
    const numericValue = value === undefined || value === null || value === "" ? null : Number(value);
    if (numericValue === null ? current !== null : !Number.isFinite(current) || current !== numericValue) {
      setText(numericValue === null ? "" : String(numericValue));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);
  return (
    <div className="relative">
      <input
        type="text"
        inputMode="decimal"
        value={text}
        onChange={(e) => {
          const raw = e.target.value;
          setText(raw);
          if (raw.trim() === "") {
            onChange(null);
            onError?.(null);
            return;
          }
          const trimmed = raw.trim();
          if (!/^-?\d+(?:\.\d*)?$/.test(trimmed) || trimmed === "-") {
            onError?.("Enter a valid number");
            return;
          }
          const num = Number(trimmed);
          if (!Number.isFinite(num)) {
            onError?.("Enter a valid number");
            return;
          }
          onChange(num);
          onError?.(null);
        }}
        className={`w-full rounded-lg border bg-white px-2.5 py-1.5 text-sm font-normal text-stone-800 ${unit ? "pr-14" : ""} border-stone-300`}
      />
      {unit && (
        <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-[11px] font-normal text-stone-400">
          {unit}
        </span>
      )}
    </div>
  );
}

export default function NewRecipe() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const fromId = params.get("from") ? Number(params.get("from")) : null;
  const queryClient = useQueryClient();
  const providersQuery = useQuery({ queryKey: ["model-providers"], queryFn: getModelProviders });
  const fromQuery = useQuery({ queryKey: ["recipe", fromId], queryFn: () => getRecipe(fromId!), enabled: !!fromId });

  const [engine, setEngine] = useState("llama_cpp");
  const schemaQuery = useQuery({ queryKey: ["recipe-schema", engine], queryFn: () => getRecipeSchema(engine) });

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [model, setModel] = useState<RecipeModelDraft>({ ...EMPTY_MODEL });
  const [payload, setPayload] = useState<Record<string, unknown>>({});
  const [payloadText, setPayloadText] = useState("{}");
  const [jsonError, setJsonError] = useState("");
  const [urlInput, setUrlInput] = useState("");
  const [inspectResult, setInspectResult] = useState<InspectResult | null>(null);
  const [selectedQuantId, setSelectedQuantId] = useState("");
  const [localErrors, setLocalErrors] = useState<Record<string, string>>({});
  const [showRawJson, setShowRawJson] = useState(false);

  const initializedFrom = useRef(false);
  const initializedEngine = useRef<string | null>(null);
  const resetOnSchema = useRef(false);
  const autoNameRef = useRef("");

  const setPayloadBoth = (next: Record<string, unknown>) => {
    setPayload(next);
    setPayloadText(JSON.stringify(next, null, 2));
  };

  const patch = (path: (string | number)[], value: unknown) => {
    setPayloadBoth(setPath(payload, path, value) as Record<string, unknown>);
  };

  useEffect(() => {
    const schema = schemaQuery.data;
    if (!schema) return;
    if (initializedEngine.current !== null && !resetOnSchema.current) return;
    setPayloadBoth(schema.default_payload);
    setJsonError("");
    setLocalErrors({});
    setModel((prev) => ({ ...prev, format: prev.format || schema.default_model.format || "" }));
    initializedEngine.current = schema.engine;
    resetOnSchema.current = false;
  }, [schemaQuery.data]);

  useEffect(() => {
    if (!fromId || initializedFrom.current || !fromQuery.data) return;
    initializedFrom.current = true;
    const { recipe } = fromQuery.data;
    setEngine(recipe.engine);
    initializedEngine.current = recipe.engine;
    resetOnSchema.current = false;
    setInspectResult(null);
    setName("");
    setDescription(recipe.description);
    setModel({ ...EMPTY_MODEL, ...recipe.model });
    setPayloadBoth(recipe.payload);
    setJsonError("");
    setLocalErrors({});
  }, [fromId, fromQuery.data]);

  const validation = useQuery({
    queryKey: ["validate-recipe", engine, payloadText],
    queryFn: () => validateRecipe({ engine, payload }),
    enabled: !!payload && Object.keys(payload).length > 0 && !jsonError,
  });

  const inspect = useMutation({
    mutationFn: inspectRecipeUrl,
    onSuccess: (result) => {
      setInspectResult(result);
      setSelectedQuantId(result.selected_quant_id);
      setEngine(result.engine);
      initializedEngine.current = result.engine;
      resetOnSchema.current = false;
      setModel({ ...EMPTY_MODEL, ...result.model });
      setPayloadBoth(result.payload);
      setJsonError("");
      setLocalErrors({});
      setName(result.recipe_name);
      autoNameRef.current = result.recipe_name;
      setDescription("");
    },
  });

  const save = useMutation({
    mutationFn: () =>
      createRecipe({
        name,
        engine,
        description,
        payload,
        model,
      }),
    onSuccess: (recipe) => {
      void queryClient.invalidateQueries();
      navigate(`/recipes/${recipe.id}`);
    },
  });

  const providers = providersQuery.data?.providers || [];
  const modelProvider = resolveProviderFromCatalog(model.family, name, providers);
  const schema = schemaQuery.data;
  const fields = schema?.fields || [];
  const issueMap = useMemo(() => {
    const map = new Map<string, { errors: string[]; warnings: string[] }>();
    for (const issue of validation.data?.issues || []) {
      const entry = map.get(issue.path) || { errors: [], warnings: [] };
      if (issue.level === "error") entry.errors.push(issue.message);
      else entry.warnings.push(issue.message);
      map.set(issue.path, entry);
    }
    return map;
  }, [validation.data]);
  const familySuggestions = useMemo(() => {
    const set = new Set<string>();
    for (const provider of providers) {
      set.add(provider.name);
      for (const alias of provider.aliases) set.add(alias);
    }
    if (model.family) set.add(model.family);
    return [...set].sort();
  }, [providers, model.family]);

  const hasLocalErrors = Object.values(localErrors).some(Boolean);
  const canSave = Boolean(
    name.trim() &&
      !jsonError &&
      !hasLocalErrors &&
      validation.data?.valid &&
      !validation.isFetching &&
      !save.isPending,
  );

  const setLocalError = (pathKey: string, message: string | null) => {
    setLocalErrors((prev) => {
      const next = { ...prev };
      if (message) next[pathKey] = message;
      else delete next[pathKey];
      return next;
    });
  };

  const handleEngineChange = (nextEngine: string) => {
    setEngine(nextEngine);
    setInspectResult(null);
    setSelectedQuantId("");
    initializedEngine.current = null;
    resetOnSchema.current = true;
    setModel((prev) => ({ ...prev, format: nextEngine === "basalt" ? "basalt" : "gguf" }));
  };

  const handleQuantChange = (optionId: string) => {
    if (!inspectResult) return;
    const option = inspectResult.quant_options.find((o) => o.id === optionId);
    if (!option) return;
    setSelectedQuantId(optionId);
    setModel((prev) => ({
      ...prev,
      quant: option.quant,
      file_size_bytes: option.size_bytes,
      file_path: option.model_path ?? prev.file_path,
    }));
    const nextPayload: Record<string, unknown> = JSON.parse(JSON.stringify(payload));
    if (inspectResult.engine === "llama_cpp") {
      const preset = { ...((nextPayload.preset as Record<string, unknown>) || {}) };
      preset["hf-repo"] = option.hf_repo || inspectResult.repo_id;
      nextPayload.preset = preset;
    } else {
      const models = Array.isArray(nextPayload.models) ? [...nextPayload.models] : [{}];
      const first = { ...((models[0] as Record<string, unknown>) || {}) };
      first.model = option.model_path || "";
      models[0] = first;
      nextPayload.models = models;
    }
    setPayloadBoth(nextPayload);
    if (!name || name === autoNameRef.current) {
      const suggested = slugify(`${inspectResult.model.family || ""}-${option.quant || ""}`);
      setName(suggested);
      autoNameRef.current = suggested;
    }
  };

  const renderField = (field: RecipeField, index: number) => {
    const pathKey = field.path.join(".");
    const value = getPath(payload, field.path);
    const issue = issueMap.get(pathKey);
    const error = localErrors[pathKey] || issue?.errors[0];
    const warning = issue?.warnings[0];
    const required = field.required || Boolean(field.required_unless);
    const label = field.label;
    const help = field.help;
    const inputId = `field-${index}-${pathKey.replace(/[^a-zA-Z0-9]/g, "-")}`;
    let control: React.ReactNode;
    if (field.type === "int" || field.type === "float") {
      control = (
        <NumberInput
          value={value}
          unit={field.unit}
          onChange={(v) => patch(field.path, v === null ? undefined : v)}
          onError={(message) => setLocalError(pathKey, message)}
        />
      );
    } else if (field.type === "bool") {
      const boolValue = value === undefined || value === null ? "" : value ? "true" : "false";
      control = (
        <select
          value={boolValue}
          onChange={(e) => patch(field.path, e.target.value === "" ? undefined : e.target.value === "true")}
          className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm font-normal"
        >
          <option value="">Default</option>
          <option value="true">true</option>
          <option value="false">false</option>
        </select>
      );
    } else if (field.type === "enum") {
      const options = field.options || [];
      const current = value === undefined || value === null ? "" : String(value);
      const allOptions = current && !options.includes(current) ? [...options, current] : options;
      control = (
        <select
          value={current}
          onChange={(e) => patch(field.path, e.target.value === "" ? undefined : e.target.value)}
          className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm font-normal"
        >
          {!required && <option value="">Default</option>}
          {allOptions.map((opt) => <option key={opt} value={opt}>{opt}</option>)}
        </select>
      );
    } else {
      const listId = field.suggestions?.length ? inputId : undefined;
      control = (
        <>
          <TextInput
            value={value}
            list={listId}
            onChange={(v) => patch(field.path, v === "" ? undefined : v)}
            placeholder={field.suggestions?.[0] || ""}
          />
          {listId && (
            <datalist id={listId}>
              {field.suggestions?.map((s) => <option key={s} value={s} />)}
            </datalist>
          )}
        </>
      );
    }
    return (
      <Field key={pathKey} label={label} hint={help} required={required} error={error} warning={warning}>
        {control}
      </Field>
    );
  };

  if (schemaQuery.isLoading || providersQuery.isLoading) {
    return <Spinner label="Loading recipe builder…" />;
  }
  if (schemaQuery.isError) return <ErrorBox error={schemaQuery.error} />;
  if (!schema) return <Spinner label="Loading recipe builder…" />;
  if (fromId && fromQuery.isLoading) return <Spinner label="Loading recipe to copy…" />;
  if (fromId && fromQuery.isError) return <ErrorBox error={fromQuery.error} />;

  const groupedFields = schema.groups
    .filter((g) => g !== "advanced")
    .map((group) => ({ group, items: fields.filter((f) => f.group === group) }))
    .filter((group) => group.items.length > 0);
  const advancedFields = fields.filter((f) => f.group === "advanced");
  const selectedOption = inspectResult?.quant_options.find((o) => o.id === selectedQuantId);
  const inspectedProvider = resolveProviderFromCatalog(inspectResult?.model.family, inspectResult?.repo_id, providers) || inspectResult?.provider || null;

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader
        title={fromId ? "Copy recipe" : "New recipe"}
        subtitle={fromId ? `Copying ${fromQuery.data?.recipe.name}. Enter a new name; the copy is independent.` : "Paste a Hugging Face model repo to autofill the recipe, or configure the engine manually."}
        actions={<Link to="/recipes" className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50">Cancel</Link>}
      />

      <Card className="mb-4 p-5">
        <div className="flex items-center gap-2 text-sm font-semibold"><Link2 size={15} /> Import from Hugging Face</div>
        <div className="mt-1 text-xs text-stone-500">
          Supports GGUF repos for llama.cpp and .basalt repos for Basalt. Metadata is inspected only; model weights are not downloaded.
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          <input
            value={urlInput}
            onChange={(e) => setUrlInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                if (urlInput.trim()) inspect.mutate(urlInput.trim());
              }
            }}
            placeholder="https://huggingface.co/owner/model-GGUF or owner/repo"
            className="min-w-[16rem] flex-1 rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm"
          />
          <button
            type="button"
            disabled={!urlInput.trim() || inspect.isPending}
            onClick={() => inspect.mutate(urlInput.trim())}
            className="rounded-lg bg-stone-900 px-3 py-2 text-sm font-medium text-white hover:bg-stone-800 disabled:opacity-50"
          >
            {inspect.isPending ? "Inspecting…" : "Fetch metadata"}
          </button>
        </div>
        {inspect.isError && <div className="mt-3"><ErrorBox error={inspect.error} /></div>}
        {inspectResult && (
          <div className="mt-4 rounded-lg border border-stone-200 bg-stone-50/70 p-3 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              {inspectedProvider && <ModelFamilyIcon provider={inspectedProvider} family={inspectResult.model.family} fallback={inspectResult.repo_id} />}
              <span className="font-medium text-stone-800">{inspectResult.repo_id}</span>
              <Pill tone={inspectResult.engine === "basalt" ? "info" : "neutral"}>{inspectResult.engine_labels[inspectResult.engine] || inspectResult.engine}</Pill>
              {inspectedProvider && <span className="text-stone-500">Provider: {inspectedProvider.name}</span>}
            </div>
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <label className="grid gap-1 font-medium text-stone-700">
                Quant / file
                {inspectResult.quant_options.length > 1 ? (
                  <select
                    value={selectedQuantId}
                    onChange={(e) => handleQuantChange(e.target.value)}
                    className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm font-normal"
                  >
                    {inspectResult.quant_options.map((o) => (
                      <option key={o.id} value={o.id}>
                        {o.label}{o.size_bytes != null ? ` · ${fmtBytes(o.size_bytes)}` : ""}
                      </option>
                    ))}
                  </select>
                ) : (
                  <div className="rounded-lg border border-stone-200 bg-white px-2.5 py-1.5 font-normal text-stone-700">
                    {selectedOption?.label || "—"}{selectedOption?.size_bytes != null ? ` · ${fmtBytes(selectedOption.size_bytes)}` : ""}
                  </div>
                )}
              </label>
              <div className="grid content-start gap-1">
                <span className="font-medium text-stone-700">Autofilled</span>
                <div className="font-normal text-stone-600">
                  {inspectResult.engine === "llama_cpp" ? "hf-repo, quant, size, source metadata, context (if detected)" : "model path, quant, size, source metadata, context (if detected)"}
                </div>
              </div>
            </div>
            {inspectResult.warnings.length > 0 && (
              <div className="mt-3 space-y-1">
                {inspectResult.warnings.map((w) => (
                  <div key={w} className="flex items-start gap-1.5 text-amber-800"><TriangleAlert size={13} className="mt-0.5 shrink-0" /> {w}</div>
                ))}
              </div>
            )}
          </div>
        )}
      </Card>

      <form
        className="grid gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (canSave) save.mutate();
        }}
      >
        <Card className="p-5">
          <div className="mb-3 text-sm font-semibold">Recipe</div>
          <div className="grid gap-3 md:grid-cols-2">
            <Field label="Name" required hint={fromId ? "Must be different from the original recipe name." : "Unique recipe name."}>
              <TextInput value={name} onChange={(v) => { setName(v); if (v !== autoNameRef.current) autoNameRef.current = ""; }} placeholder="e.g. qwen4-35b-nvfp4" />
            </Field>
            <Field label="Engine" required>
              <select value={engine} onChange={(e) => handleEngineChange(e.target.value)} className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm font-normal">
                <option value="llama_cpp">llama.cpp</option>
                <option value="basalt">Basalt</option>
              </select>
            </Field>
            <div className="md:col-span-2"><Field label="Description"><TextInput value={description} onChange={setDescription} placeholder="optional" /></Field></div>
          </div>
        </Card>

        <Card className="p-5">
          <div className="mb-3 text-sm font-semibold">Model</div>
          <div className="grid gap-3 md:grid-cols-2">
            <Field
              label="Family"
              hint="Used for provider logo and card color."
              warning={(model.family || "").trim() && !modelProvider ? "Unknown family — card will use a monogram fallback" : undefined}
            >
              <div className="grid gap-1">
                <TextInput value={model.family || ""} onChange={(v) => { setModel({ ...model, family: v }); if (!name || name === autoNameRef.current) { const suggested = slugify(`${v}-${model.quant || ""}`); if (suggested !== "task") { setName(suggested); autoNameRef.current = suggested; } } }} placeholder="e.g. Qwen4-35B-A3B" list="family-suggestions" />
                <datalist id="family-suggestions">
                  {familySuggestions.map((s) => <option key={s} value={s} />)}
                </datalist>
                {(model.family || "").trim() && (
                  <div className={`flex items-center gap-1.5 text-[11px] font-normal ${modelProvider ? "text-stone-600" : "text-amber-700"}`}>
                    {modelProvider && (
                      <span className="inline-flex h-5 w-5 items-center justify-center rounded" style={{ backgroundColor: `${modelProvider.color}18`, color: modelProvider.color }}>
                        <ModelFamilyIcon provider={modelProvider} family={model.family} fallback={name} />
                      </span>
                    )}
                    {modelProvider ? modelProvider.name : "Unknown family — monogram fallback"}
                  </div>
                )}
              </div>
            </Field>
            <div className="grid gap-1">
              <Field label="Format" required>
                <select value={model.format || ""} onChange={(e) => setModel({ ...model, format: e.target.value })} className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm font-normal">
                  <option value="">Choose…</option>
                  <option value="gguf">gguf</option>
                  <option value="basalt">basalt</option>
                </select>
              </Field>
              <Field label="Reasoning effort" hint="Recipes always request max effort; mapped per engine/model.">
                <div className="rounded-lg border border-stone-200 bg-stone-50 px-2.5 py-1.5 text-sm font-normal text-stone-700">max</div>
              </Field>
            </div>
            <Field label="Quant">
              <TextInput value={model.quant || ""} onChange={(v) => setModel({ ...model, quant: v })} placeholder="e.g. UD-IQ4_XS" />
            </Field>
          </div>
          <details className="mt-3 rounded-lg border border-stone-200 bg-stone-50/40 px-3 py-2 text-xs">
            <summary className="flex cursor-pointer items-center gap-1.5 font-medium text-stone-600"><ChevronDown size={13} /> More model details (optional)</summary>
            <div className="mt-3 grid gap-3 md:grid-cols-3">
              <Field label="Source URL"><TextInput value={model.source_url || ""} onChange={(v) => setModel({ ...model, source_url: v })} /></Field>
              <Field label="Source revision"><TextInput value={model.source_revision || ""} onChange={(v) => setModel({ ...model, source_revision: v })} /></Field>
              <Field label="File path on atlas"><TextInput value={model.file_path || ""} onChange={(v) => setModel({ ...model, file_path: v })} /></Field>
              <Field label="File hash"><TextInput value={model.file_hash || ""} onChange={(v) => setModel({ ...model, file_hash: v })} /></Field>
              <div className="grid gap-1 text-xs font-medium text-stone-700">
                <span>File size</span>
                <TextInput value={model.file_size_bytes} onChange={(v) => setModel({ ...model, file_size_bytes: v === "" ? null : Number(v) })} />
              </div>
              <div className="grid gap-1 text-xs font-medium text-stone-700">
                <span>bpw</span>
                <TextInput value={model.bpw} onChange={(v) => setModel({ ...model, bpw: v === "" ? null : Number(v) })} />
              </div>
              <div className="grid gap-1 text-xs font-medium text-stone-700">
                <span>Params total (B)</span>
                <TextInput value={model.params_total_b} onChange={(v) => setModel({ ...model, params_total_b: v === "" ? null : Number(v) })} />
              </div>
              <div className="grid gap-1 text-xs font-medium text-stone-700">
                <span>Params active (B)</span>
                <TextInput value={model.params_active_b} onChange={(v) => setModel({ ...model, params_active_b: v === "" ? null : Number(v) })} />
              </div>
              <Field label="Notes"><TextInput value={model.notes || ""} onChange={(v) => setModel({ ...model, notes: v })} /></Field>
            </div>
          </details>
        </Card>

        <Card className="p-5">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <div className="text-sm font-semibold">Engine parameters</div>
            <span className="text-[11px] text-stone-500">Fields marked <span className="text-rose-600">*</span> are required</span>
          </div>
          {groupedFields.map(({ group, items }) => (
            <div key={group} className="mt-4 first:mt-3">
              <div className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-stone-500">{GROUP_LABELS[group] || group}</div>
              <div className="grid gap-3 sm:grid-cols-2">
                {items.map((field) => renderField(field, fields.indexOf(field)))}
              </div>
            </div>
          ))}
          {advancedFields.length > 0 && (
            <details className="mt-4 rounded-lg border border-stone-200 bg-stone-50/40 px-3 py-2 text-xs">
              <summary className="flex cursor-pointer items-center gap-1.5 font-medium text-stone-600"><ChevronDown size={13} /> Advanced engine options</summary>
              <div className="mt-3 grid gap-3 sm:grid-cols-2">
                {advancedFields.map((field) => renderField(field, fields.indexOf(field)))}
              </div>
            </details>
          )}
        </Card>

        <Card className="p-4">
          <button type="button" onClick={() => setShowRawJson((v) => !v)} className="flex w-full items-center justify-between text-left text-sm font-semibold text-stone-700">
            <span>Advanced JSON payload</span>
            <span className="flex items-center gap-2 text-xs font-normal text-stone-500">{showRawJson ? "Hide" : "Show"} <ChevronDown size={14} className={showRawJson ? "rotate-180 transition" : "transition"} /></span>
          </button>
          {showRawJson && (
            <div className="mt-3">
              <CodeMirror
                value={payloadText}
                height="320px"
                extensions={[json()]}
                onChange={(value) => {
                  setPayloadText(value);
                  try {
                    const parsed = JSON.parse(value);
                    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
                      setPayload(parsed as Record<string, unknown>);
                      setJsonError("");
                    } else {
                      setJsonError("Payload must be a JSON object");
                    }
                  } catch (err) {
                    setJsonError(`Invalid JSON: ${(err as Error).message}`);
                  }
                }}
              />
              {jsonError && <div className="mt-2 text-xs text-rose-600">{jsonError}</div>}
            </div>
          )}
          {!showRawJson && jsonError && <div className="mt-2 text-xs text-rose-600">{jsonError}</div>}
        </Card>

        <Card className="p-4">
          <div className="text-sm font-semibold">Validation</div>
          {validation.isFetching && <div className="mt-1 text-xs text-stone-500">Validating…</div>}
          {validation.data && (
            <div className="mt-2 space-y-2 text-xs">
              {validation.data.valid ? (
                <div className="flex items-center gap-1.5 text-emerald-700"><CheckCircle2 size={14} /> Valid recipe · derived max context {fmtContext(validation.data.derived.max_context)}</div>
              ) : (
                validation.data.errors.map((e) => <div key={e} className="flex items-start gap-1.5 text-rose-700"><TriangleAlert size={14} className="mt-0.5 shrink-0" /> {e}</div>)
              )}
              {validation.data.warnings.map((w) => <div key={w} className="flex items-start gap-1.5 text-amber-700"><TriangleAlert size={14} className="mt-0.5 shrink-0" /> {w}</div>)}
            </div>
          )}
          {validation.isError && <div className="mt-1 text-xs text-rose-700"><ErrorBox error={validation.error} /></div>}
          {!name.trim() && <div className="mt-2 text-xs text-rose-700">Recipe name is required.</div>}
        </Card>

        {save.isError && <ErrorBox error={save.error} />}
        <div className="flex flex-wrap items-center gap-3">
          <button type="submit" disabled={!canSave} className="rounded-lg bg-stone-900 px-4 py-2 text-sm font-medium text-white hover:bg-stone-800 disabled:opacity-50">
            {save.isPending ? "Saving…" : fromId ? "Create copy" : "Create recipe"}
          </button>
          <span className="text-xs text-stone-500">Recipe name must be unique. Measurements run automatically before the first benchmark.</span>
        </div>
      </form>
    </div>
  );
}
