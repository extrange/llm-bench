import type {
  DashboardData,
  EventRow,
  LeaderboardResponse,
  Measurement,
  MeasurementJob,
  RateCandidate,
  RecipeDetail,
  RecipeModelDraft,
  RecipeSummary,
  RunDetailResponse,
  RunSummary,
  SuiteDetail,
  SuiteSummary,
  TaskSummary,
} from "./types";

export class ApiError extends Error {
  status: number;
  body: unknown;
  constructor(message: string, status: number, body: unknown) {
    super(message);
    this.status = status;
    this.body = body;
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/v1${path}`, {
    credentials: "same-origin",
    ...init,
    headers: {
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...(init?.headers || {}),
    },
  });
  if (!response.ok) {
    let body: unknown = null;
    let message = `${response.status} ${response.statusText}`;
    try {
      body = await response.json();
      if (body && typeof body === "object" && "detail" in body) {
        const detail = (body as { detail: unknown }).detail;
        message = typeof detail === "string" ? detail : JSON.stringify(detail);
      }
    } catch {
      // ignore parse errors
    }
    throw new ApiError(message, response.status, body);
  }
  return (await response.json()) as T;
}

export const getDashboard = () => api<DashboardData>("/dashboard");
export const getAtlasStatus = () => api<import("./types").AtlasStatus>("/atlas/status");

export const getRuns = (params?: { status?: string; suite_id?: number; recipe_id?: number }) => {
  const q = new URLSearchParams();
  if (params?.status) q.set("status", params.status);
  if (params?.suite_id) q.set("suite_id", String(params.suite_id));
  if (params?.recipe_id) q.set("recipe_id", String(params.recipe_id));
  return api<{ runs: RunSummary[] }>(`/runs${q.toString() ? `?${q}` : ""}`);
};
export const getRun = (id: number) => api<RunDetailResponse>(`/runs/${id}`);
export const deleteRun = (id: number) => api<{ ok: boolean; id: number }>(`/runs/${id}`, { method: "DELETE" });
export const getRunModelEvents = (id: number) =>
  api<{ events: EventRow[]; last_id: number }>(`/runs/${id}/model-events`);
export const createRun = (body: {
  recipe_id: number;
  suite_id?: number;
  trials_per_task: number;
  harness_version: string;
  settings: Record<string, unknown>;
  reuse_existing: boolean;
}) =>
  api<RunSummary>("/runs", {
    method: "POST",
    body: JSON.stringify(body),
  });

export const getRunPreview = (params: {
  recipe_id: number;
  suite_id?: number;
  trials_per_task: number;
  reuse_existing: boolean;
}) => {
  const q = new URLSearchParams();
  q.set("recipe_id", String(params.recipe_id));
  q.set("trials_per_task", String(params.trials_per_task));
  q.set("reuse_existing", String(params.reuse_existing));
  if (params.suite_id) q.set("suite_id", String(params.suite_id));
  return api<import("./types").RunPreview>(`/runs/preview?${q}`);
};

export const getRecipes = () => api<{ recipes: RecipeSummary[] }>("/recipes");
export const getRecipe = (id: number) =>
  api<{
    recipe: RecipeDetail;
    measurements: Measurement[];
    jobs: MeasurementJob[];
    runs: RunSummary[];
  }>(`/recipes/${id}`);
export interface RecipePayload {
  name: string;
  engine: string;
  description: string;
  payload: Record<string, unknown>;
  model: RecipeModelDraft;
}
export const createRecipe = (body: RecipePayload) =>
  api<RecipeDetail>("/recipes", { method: "POST", body: JSON.stringify(body) });
export const updateRecipe = (id: number, body: { name?: string; description?: string }) =>
  api<RecipeDetail>(`/recipes/${id}`, { method: "PATCH", body: JSON.stringify(body) });
export const deleteRecipe = (id: number) =>
  api<{ ok: boolean; id: number; runs_deleted: number }>(`/recipes/${id}`, { method: "DELETE" });
export const validateRecipe = (body: { engine: string; payload: Record<string, unknown> }) =>
  api<import("./types").ValidateResult>("/recipes/validate", {
    method: "POST",
    body: JSON.stringify(body),
  });
export const getRecipeSchema = (engine: string) =>
  api<import("./types").RecipeSchema>(`/recipes/schema?engine=${encodeURIComponent(engine)}`);
export const inspectRecipeUrl = (url: string) =>
  api<import("./types").InspectResult>("/recipes/inspect", {
    method: "POST",
    body: JSON.stringify({ url }),
  });
export const getModelProviders = () =>
  api<{ providers: import("./types").ModelProvider[] }>("/model-providers");

export const getSuites = () => api<{ suites: SuiteSummary[] }>("/suites");
export const getSuite = (id: number) => api<SuiteDetail>(`/suites/${id}`);
export const getTasks = () => api<{ tasks: TaskSummary[] }>("/tasks");
export const createSuiteVersion = (body: {
  description: string;
  manifest: Record<string, unknown>;
  tasks: {
    task_id?: number;
    based_on_task_id?: number;
    slug?: string;
    name?: string;
    prompt?: string;
    runner_type?: string;
    config?: Record<string, unknown> | null;
  }[];
}) => api<SuiteDetail>("/suites", { method: "POST", body: JSON.stringify(body) });

export const getRateNext = (suiteId?: number) =>
  api<RateCandidate>(`/rate/next${suiteId ? `?suite_id=${suiteId}` : ""}`);
export const submitRating = (body: {
  left_submission_id: number;
  right_submission_id: number;
  outcome: string;
  comment: string;
}) => api<{ ok: boolean; id: number }>("/ratings", { method: "POST", body: JSON.stringify(body) });

export const getLeaderboard = (suiteId?: number | null) => {
  const q = new URLSearchParams();
  if (suiteId) q.set("suite_id", String(suiteId));
  return api<LeaderboardResponse>(`/leaderboard${q.toString() ? `?${q}` : ""}`);
};
