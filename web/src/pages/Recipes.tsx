import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowDown,
  ArrowUp,
  ChevronsUpDown,
  Plus,
  RotateCcw,
} from "lucide-react";
import {
  columnResizingFeature,
  columnSizingFeature,
  createColumnHelper,
  createSortedRowModel,
  rowSortingFeature,
  sortFn_basic,
  sortFn_text,
  tableFeatures,
  useTable,
  type ColumnDef,
  type ColumnSizingState,
  type SortingState,
} from "@tanstack/react-table";
import { getRecipes } from "../api";
import { Card, ErrorBox, PageHeader, Pill, Spinner } from "../components/ui";
import ModelFamilyIcon from "../components/ModelFamilyIcon";
import { familyTheme, fmtContext, fmtNumber, fmtTimeAgo, themeFromColor } from "../lib";
import type { RecipeSummary } from "../types";

const SIZING_STORAGE_KEY = "llm-bench.recipes-table.column-sizing.v1";
const NUMERIC_COLUMNS = new Set(["created", "context", "vram", "decode", "prefill"]);
const ALLOWED_COLUMN_IDS = new Set(["recipe", "engine", "quant", "created", "context", "vram", "decode", "prefill"]);

const features = tableFeatures({
  rowSortingFeature,
  sortedRowModel: createSortedRowModel(),
  columnSizingFeature,
  columnResizingFeature,
  sortFns: {
    text: sortFn_text,
    basic: sortFn_basic,
  },
});

const columnHelper = createColumnHelper<typeof features, RecipeSummary>();
const columns: ColumnDef<typeof features, RecipeSummary, any>[] = [
  columnHelper.accessor((r) => r.name, {
    id: "recipe",
    header: "Recipe",
    size: 137,
    minSize: 120,
    maxSize: 460,
    sortFn: "text",
    sortDescFirst: false,
  }),
  columnHelper.accessor((r) => r.engine, {
    id: "engine",
    header: "Engine",
    size: 75,
    minSize: 65,
    maxSize: 160,
    sortFn: "text",
    sortDescFirst: false,
  }),
  columnHelper.accessor((r) => r.model?.quant ?? "", {
    id: "quant",
    header: "Quant",
    size: 78,
    minSize: 70,
    maxSize: 180,
    sortFn: "text",
    sortDescFirst: false,
  }),
  columnHelper.accessor((r) => {
    if (!r.created_at) return undefined;
    const timestamp = new Date(r.created_at).getTime();
    return Number.isNaN(timestamp) ? undefined : timestamp;
  }, {
    id: "created",
    header: "Created",
    size: 66,
    minSize: 56,
    maxSize: 150,
    sortFn: "basic",
    sortDescFirst: true,
    sortUndefined: "last",
  }),
  columnHelper.accessor((r) => r.max_context ?? undefined, {
    id: "context",
    header: "Context",
    size: 72,
    minSize: 54,
    maxSize: 140,
    sortFn: "basic",
    sortDescFirst: true,
    sortUndefined: "last",
  }),
  columnHelper.accessor((r) => r.measurements?.max_context?.peak_vram_mb ?? undefined, {
    id: "vram",
    header: "Peak VRAM (MB)",
    size: 57,
    minSize: 57,
    maxSize: 150,
    sortFn: "basic",
    sortDescFirst: true,
    sortUndefined: "last",
  }),
  columnHelper.accessor((r) => r.measurements?.profile?.decode_tps ?? undefined, {
    id: "decode",
    header: "Decode tok/s",
    size: 64,
    minSize: 58,
    maxSize: 140,
    sortFn: "basic",
    sortDescFirst: true,
    sortUndefined: "last",
  }),
  columnHelper.accessor((r) => r.measurements?.profile?.prefill_tps ?? undefined, {
    id: "prefill",
    header: "Prefill tok/s",
    size: 66,
    minSize: 60,
    maxSize: 150,
    sortFn: "basic",
    sortDescFirst: true,
    sortUndefined: "last",
  }),
];

function loadColumnSizing(): ColumnSizingState {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.localStorage.getItem(SIZING_STORAGE_KEY);
    if (!raw) return {};
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
    const result: ColumnSizingState = {};
    for (const [id, value] of Object.entries(parsed as Record<string, unknown>)) {
      if (ALLOWED_COLUMN_IDS.has(id) && typeof value === "number" && Number.isFinite(value) && value > 0) {
        result[id] = value;
      }
    }
    return result;
  } catch {
    return {};
  }
}

function SortIcon({ direction }: { direction: false | "asc" | "desc" }) {
  if (direction === "asc") return <ArrowUp size={12} className="shrink-0" />;
  if (direction === "desc") return <ArrowDown size={12} className="shrink-0" />;
  return <ChevronsUpDown size={12} className="shrink-0 opacity-30" />;
}

export default function Recipes() {
  const navigate = useNavigate();
  const query = useQuery({ queryKey: ["recipes"], queryFn: getRecipes });
  const [q, setQ] = useState("");
  const [engine, setEngine] = useState("");
  const [sorting, setSorting] = useState<SortingState>([{ id: "recipe", desc: false }]);
  const [columnSizing, setColumnSizing] = useState<ColumnSizingState>(loadColumnSizing);

  useEffect(() => {
    try {
      window.localStorage.setItem(SIZING_STORAGE_KEY, JSON.stringify(columnSizing));
    } catch {
      // Ignore storage errors (for example private browsing quota).
    }
  }, [columnSizing]);

  const recipes = useMemo(() => {
    const rows = query.data?.recipes || [];
    return rows
      .filter((r) => {
        if (engine && r.engine !== engine) return false;
        if (!q) return true;
        const hay = `${r.name} ${r.engine} ${r.model?.family || ""} ${r.model?.quant || ""} ${r.model?.format || ""} ${r.description}`.toLowerCase();
        return hay.includes(q.toLowerCase());
      })
      .sort((a, b) => a.name.localeCompare(b.name));
  }, [query.data, q, engine]);

  const table = useTable({
    features,
    columns,
    data: recipes,
    getRowId: (row) => String(row.id),
    state: { sorting, columnSizing },
    onSortingChange: setSorting,
    onColumnSizingChange: setColumnSizing,
    enableSortingRemoval: false,
    enableMultiSort: false,
    enableColumnResizing: true,
    columnResizeMode: "onChange",
    columnResizeDirection: "ltr",
  });

  const resetColumns = () => {
    table.resetColumnSizing(true);
    setColumnSizing({});
    setSorting([{ id: "recipe", desc: false }]);
    try {
      window.localStorage.removeItem(SIZING_STORAGE_KEY);
    } catch {
      // Ignore storage errors.
    }
  };

  return (
    <div>
      <PageHeader
        title="Recipes"
        subtitle="Immutable serving configurations: model + engine + runtime parameters. Copy a recipe to change anything except name/description."
        actions={
          <Link to="/recipes/new" className="inline-flex items-center gap-1.5 rounded-lg bg-stone-900 px-3 py-2 text-sm font-medium text-white hover:bg-stone-800">
            <Plus size={15} /> New recipe
          </Link>
        }
      />
      <div className="mb-4 flex flex-wrap gap-2">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search recipes, quants, families…" className="w-72 max-w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm" />
        <select value={engine} onChange={(e) => setEngine(e.target.value)} className="rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm">
          <option value="">All engines</option>
          <option value="basalt">Basalt</option>
          <option value="llama_cpp">llama.cpp</option>
        </select>
      </div>
      {query.isLoading ? <Spinner /> : query.isError ? <ErrorBox error={query.error} /> : (
        <Card className="overflow-hidden">
          <div className="flex items-center justify-between border-b border-stone-200 px-3 py-2 text-xs text-stone-500">
            <span>{recipes.length} recipe{recipes.length === 1 ? "" : "s"} · click a column to sort · drag header edges to resize</span>
            <button
              type="button"
              onClick={resetColumns}
              title="Reset saved column widths and sort order"
              className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-medium text-stone-500 hover:bg-stone-100 hover:text-stone-800"
            >
              <RotateCcw size={12} /> Reset columns & sort
            </button>
          </div>
          <div className="overflow-x-auto">
            <table
              className="w-full table-fixed text-sm"
              style={{ width: "100%", minWidth: `${table.getTotalSize()}px` }}
            >
              <colgroup>
                {table.getHeaderGroups()[0]?.headers.map((header) => (
                  <col key={header.id} style={{ width: `${header.getSize()}px` }} />
                ))}
              </colgroup>
              <thead className="bg-stone-50 text-left text-[11px] uppercase tracking-wide text-stone-500">
                {table.getHeaderGroups().map((headerGroup) => (
                  <tr key={headerGroup.id}>
                    {headerGroup.headers.map((header) => {
                      const sorted = header.column.getIsSorted();
                      const numeric = NUMERIC_COLUMNS.has(header.column.id);
                      return (
                        <th
                          key={header.id}
                          scope="col"
                          aria-sort={sorted === "asc" ? "ascending" : sorted === "desc" ? "descending" : "none"}
                          className={`relative py-2.5 ${header.column.id === "recipe" ? "pl-2 pr-1.5" : header.column.id === "prefill" ? "pl-1.5 pr-2" : "px-1.5"} ${numeric ? "text-right" : "text-left"}`}
                        >
                          <button
                            type="button"
                            onClick={(e) => header.column.getToggleSortingHandler()?.(e)}
                            className={`flex w-full items-center gap-1 text-[11px] font-semibold uppercase tracking-wide text-stone-500 hover:text-stone-800 ${numeric ? "justify-end" : ""}`}
                            title={`Sort by ${String(header.column.columnDef.header)}`}
                          >
                            <span><table.FlexRender header={header} /></span>
                            <SortIcon direction={sorted} />
                          </button>
                          {header.column.getCanResize() && (
                            <div
                              onMouseDown={header.getResizeHandler()}
                              onTouchStart={header.getResizeHandler()}
                              onDoubleClick={(e) => {
                                e.stopPropagation();
                                header.column.resetSize();
                              }}
                              className="group absolute right-0 top-0 flex h-full w-2.5 cursor-col-resize touch-none select-none items-center justify-center"
                              title="Drag to resize column; double-click to reset"
                            >
                              <span
                                className={`pointer-events-none h-5 w-0.5 rounded-full transition-colors ${
                                  header.column.getIsResizing()
                                    ? "bg-emerald-500"
                                    : "bg-stone-300/80 group-hover:bg-emerald-400"
                                }`}
                              />
                            </div>
                          )}
                        </th>
                      );
                    })}
                  </tr>
                ))}
              </thead>
              <tbody className="divide-y divide-stone-100">
                {table.getRowModel().rows.map((row) => {
                  const r = row.original;
                  return (
                    <tr
                      key={row.id}
                      tabIndex={0}
                      role="link"
                      onClick={() => navigate(`/recipes/${r.id}`)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          navigate(`/recipes/${r.id}`);
                        }
                      }}
                      className="cursor-pointer align-top hover:bg-stone-50 focus:bg-stone-50 focus:outline-none"
                    >
                      {row.getAllCells().map((cell) => {
                        const id = cell.column.id;
                        if (id === "recipe") {
                          const model = r.model;
                          const provider = model?.provider || null;
                          const theme = provider ? themeFromColor(provider.color, provider.id) : familyTheme(model?.family, r.name);
                          return (
                            <td key={cell.id} className="overflow-hidden py-3 pl-2 pr-1.5">
                              <div className="flex items-start gap-2.5">
                                <span
                                  className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg"
                                  style={{ backgroundColor: theme.iconBg, color: theme.iconText }}
                                >
                                  <ModelFamilyIcon provider={provider} family={model?.family} fallback={r.name} />
                                </span>
                                <div className="min-w-0">
                                  <Link
                                    to={`/recipes/${r.id}`}
                                    onClick={(e) => e.stopPropagation()}
                                    className="block break-words font-semibold leading-tight text-stone-900 hover:text-emerald-800 hover:underline"
                                  >
                                    {r.name}
                                  </Link>
                                  <div className="mt-0.5 text-xs text-stone-500">{model?.family || "—"}</div>
                                  {r.description && (
                                    <div className="mt-1 line-clamp-1 text-[11px] text-stone-500" title={r.description}>{r.description}</div>
                                  )}
                                </div>
                              </div>
                            </td>
                          );
                        }
                        if (id === "engine") {
                          return (
                            <td key={cell.id} className="overflow-hidden whitespace-nowrap px-1.5 py-3">
                              <span
                                className={`inline-flex rounded-full px-1.5 py-0.5 text-[10px] font-medium ring-1 ring-inset ${
                                  r.engine === "basalt"
                                    ? "bg-sky-50 text-sky-700 ring-sky-200"
                                    : "bg-stone-100 text-stone-600 ring-stone-200"
                                }`}
                              >
                                {r.engine}
                              </span>
                            </td>
                          );
                        }
                        if (id === "quant") {
                          return (
                            <td
                              key={cell.id}
                              className="overflow-hidden whitespace-nowrap px-1.5 py-3"
                              title={[
                                r.model?.format,
                                r.model?.bpw !== null && r.model?.bpw !== undefined ? `${fmtNumber(r.model.bpw, 2)} bpw` : null,
                              ].filter(Boolean).join(" · ") || undefined}
                            >
                              {r.model?.quant ? (
                                <span className="inline-flex rounded-full bg-stone-100 px-1.5 py-0.5 font-mono text-[10px] text-stone-600 ring-1 ring-inset ring-stone-200">
                                  {r.model.quant}
                                </span>
                              ) : (
                                <span className="text-stone-400">—</span>
                              )}
                            </td>
                          );
                        }
                        if (id === "created") {
                          return (
                            <td
                              key={cell.id}
                              className="whitespace-nowrap px-1.5 py-3 text-right text-xs text-stone-500"
                              title={r.created_at ? new Date(r.created_at).toLocaleString() : undefined}
                            >
                              {r.created_at ? fmtTimeAgo(r.created_at) : <span className="text-stone-400">—</span>}
                            </td>
                          );
                        }
                        if (id === "context") {
                          return (
                            <td key={cell.id} className="whitespace-nowrap px-1.5 py-3 text-right tabular-nums">
                              {r.max_context ? fmtContext(r.max_context) : <span className="text-stone-400">—</span>}
                            </td>
                          );
                        }
                        if (id === "vram") {
                          const peak = r.measurements?.max_context?.peak_vram_mb;
                          return (
                            <td
                              key={cell.id}
                              className="whitespace-nowrap px-1.5 py-3 text-right tabular-nums"
                              title={peak != null ? "Peak GPU VRAM (MB) during the max-context measurement" : undefined}
                            >
                              {peak != null ? fmtNumber(peak, 0) : <span className="text-stone-400">—</span>}
                            </td>
                          );
                        }
                        if (id === "decode") {
                          const profile = r.measurements?.profile;
                          return (
                            <td
                              key={cell.id}
                              className="whitespace-nowrap px-1.5 py-3 text-right tabular-nums"
                              title={profile?.decode_tokens != null ? `${fmtNumber(profile.decode_tokens, 0)} generated tokens (cap ${fmtNumber(profile.max_decode_tokens ?? 10000, 0)})` : undefined}
                            >
                              {profile?.decode_tps != null ? fmtNumber(profile.decode_tps, 0) : <span className="text-stone-400">—</span>}
                            </td>
                          );
                        }
                        const profile = r.measurements?.profile;
                        return (
                          <td
                            key={cell.id}
                            className="whitespace-nowrap py-3 pl-1.5 pr-2 text-right tabular-nums"
                            title={profile?.prefill_tokens != null ? `${fmtNumber(profile.prefill_tokens, 0)} prompt tokens` : undefined}
                          >
                            {profile?.prefill_tps != null ? fmtNumber(profile.prefill_tps, 0) : <span className="text-stone-400">—</span>}
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
                {recipes.length === 0 && (
                  <tr>
                    <td colSpan={8} className="px-4 py-8 text-center text-sm text-stone-500">No recipes match.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
