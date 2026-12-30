export type ID = number;

export interface ModelProvider {
  id: string;
  name: string;
  color: string;
  aliases: string[];
  logo_url: string | null;
}

export interface RecipeModel {
  family: string;
  format: string;
  quant: string;
  source_url: string;
  source_revision: string;
  file_path: string;
  file_hash: string;
  file_size_bytes: number | null;
  params_total_b: number | null;
  params_active_b: number | null;
  bpw: number | null;
  notes: string;
  provider?: ModelProvider | null;
}

export interface RecipeModelDraft {
  family?: string;
  format?: string;
  quant?: string;
  source_url?: string;
  source_revision?: string;
  file_path?: string;
  file_hash?: string;
  file_size_bytes?: number | null;
  params_total_b?: number | null;
  params_active_b?: number | null;
  bpw?: number | null;
  notes?: string;
}

export interface Measurement {
  id: ID;
  recipe_id: ID;
  kind: string;
  label: string;
  configured_max_context: number | null;
  tested: boolean;
  baseline_vram_mb: number | null;
  peak_vram_mb: number | null;
  host_ram_peak_mb: number | null;
  prefill_tps: number | null;
  decode_tps: number | null;
  decode_tokens?: number | null;
  max_decode_tokens?: number | null;
  prefill_tokens?: number | null;
  load_time_s: number | null;
  notes: string;
  raw: Record<string, unknown>;
  created_at: string | null;
}

export interface RecipeSummary {
  id: ID;
  name: string;
  label: string;
  engine: string;
  description: string;
  reasoning_effort: string;
  model: RecipeModel;
  max_context: number | null;
  created_at: string | null;
  measurements?: {
    max_context: Measurement | null;
    profile: Measurement | null;
  };
}

export interface RecipeDetail extends RecipeSummary {
  payload: Record<string, unknown>;
}

export interface MeasurementJob {
  id: ID;
  recipe_id: ID;
  recipe?: RecipeSummary | null;
  status: string;
  kind: string;
  label: string;
  settings: Record<string, unknown>;
  error: string;
  created_at: string | null;
  started_at: string | null;
  completed_at: string | null;
}

export interface RecipeField {
  path: (string | number)[];
  label: string;
  type: string;
  group: string;
  required: boolean;
  help: string;
  options?: string[];
  suggestions?: string[];
  min?: number;
  max?: number;
  unit?: string;
  required_unless?: (string | number)[];
}

export interface RecipeSchema {
  engine: string;
  groups: string[];
  fields: RecipeField[];
  default_payload: Record<string, unknown>;
  default_model: RecipeModelDraft;
  reasoning_effort?: string;
}

export interface QuantOption {
  id: string;
  quant: string;
  label: string;
  files: string[];
  size_bytes: number | null;
  hf_repo?: string;
  model_path?: string;
}

export interface InspectResult {
  repo_id: string;
  source_url: string;
  source_revision: string;
  engine: string;
  engine_options: string[];
  engine_labels: Record<string, string>;
  model: RecipeModelDraft;
  payload: Record<string, unknown>;
  recipe_name: string;
  quant_options: QuantOption[];
  selected_quant_id: string;
  provider: ModelProvider | null;
  warnings: string[];
  context_size: number | null;
}

export interface ValidateIssue {
  path: string;
  level: "error" | "warning";
  message: string;
}

export interface ValidateResult {
  valid: boolean;
  errors: string[];
  warnings: string[];
  issues: ValidateIssue[];
  derived: { max_context: number | null };
}

export interface TaskCoverage {
  recipes: number;
  trials: number;
  ratings: number;
  versions: number;
}

export interface TaskSummary {
  id: ID;
  task_key: string;
  revision: number;
  slug: string;
  name: string;
  runner_type: string;
  prompt?: string;
  config?: Record<string, unknown>;
  config_keys: string[];
  coverage?: TaskCoverage;
  created_at: string | null;
}

export interface SuiteSummary {
  id: ID;
  name: string;
  version: number;
  version_label: string;
  label: string;
  is_current: boolean;
  archived: boolean;
  runner_type: string;
  description: string;
  task_count: number;
  task_types: Record<string, number>;
  created_at: string | null;
}

export interface SuiteDetail extends SuiteSummary {
  manifest: Record<string, unknown>;
  tasks: TaskSummary[];
}

export interface Submission {
  id: ID;
  token: string;
  entry_path: string;
  artifact_url: string;
  screenshots: { name: string; url: string }[];
  manifest: Record<string, unknown>;
  created_at: string | null;
}

export interface Trial {
  id: ID;
  run_id: ID;
  reused: boolean;
  reused_from_run_id: number | null;
  task: TaskSummary | null;
  attempt_index: number;
  status: string;
  started_at: string | null;
  completed_at: string | null;
  duration_s: number | null;
  error: string;
  tokens: Record<string, unknown>;
  objective_score: number | null;
  objective_details: Record<string, unknown>;
  metrics: Record<string, unknown>;
  harbor_job: string;
  submission: Submission | null;
}

export interface RunProgress {
  total_tasks: number;
  finished_tasks: number;
  remaining_tasks: number;
  total_trials: number;
  completed_trials: number;
  failed_trials: number;
  terminal_trials: number;
  running_trials: number;
  pending_trials: number;
  queued_trials: number;
  reused_trials: number;
}

export interface RunSummary {
  id: ID;
  recipe_id: ID;
  suite_id: ID;
  recipe: RecipeSummary | null;
  suite: SuiteSummary | null;
  harness_version: string;
  trials_per_task: number;
  reuse_existing: boolean;
  status: string;
  error: string;
  settings: Record<string, unknown>;
  atlas_applied: Record<string, unknown> | null;
  trial_counts: Record<string, number>;
  progress: RunProgress;
  created_at: string | null;
  started_at: string | null;
  completed_at: string | null;
}

export interface RunDetailResponse {
  run: RunSummary & {
    atlas_state: Record<string, unknown>;
    recipe_payload: Record<string, unknown>;
    suite_manifest: Record<string, unknown>;
  };
  trials: Trial[];
  last_event_id: number;
}

export interface AtlasStatus {
  ok?: boolean;
  error?: string;
  model_ready?: boolean;
  current?: Record<string, unknown>;
  effective?: Record<string, unknown>;
  units?: Record<string, string>;
  gpu?: {
    name?: string;
    memory_used_mb?: number;
    memory_total_mb?: number;
    utilization_pct?: number;
    power_w?: number;
    temperature_c?: number;
  };
  memory?: { mem_total_kb?: number; mem_available_kb?: number };
  last_apply_error?: string;
  now?: number;
}

export interface DashboardData {
  counts: {
    recipes: number;
    suites: number;
    runs: number;
    submissions: number;
    ratings: number;
    queued_runs: number;
    running_runs: number;
  };
  run_status: Record<string, number>;
  active_runs: RunSummary[];
  recent_runs: RunSummary[];
  measurement_jobs: MeasurementJob[];
  atlas: AtlasStatus;
}

export interface EventRow {
  id: number;
  run_id: number | null;
  trial_id: number | null;
  source: string;
  kind: string;
  request_id: string | null;
  level: string;
  message: string;
  data: Record<string, unknown>;
  created_at: string | null;
}

export interface Throughput {
  decode_tps: number | null;
  prefill_tps: number | null;
  decode_source: string | null;
  prefill_source: string | null;
  decode_tokens: number | null;
  max_decode_tokens: number | null;
  prefill_tokens: number | null;
  measured_at: string | null;
}

export interface LeaderboardObjective {
  recipe: RecipeSummary;
  mean: number;
  se: number;
  n_trials: number;
  n_tasks: number;
  total_tasks: number;
  throughput: Throughput | null;
}

export interface LeaderboardSubjective {
  recipe: RecipeSummary;
  rating: number;
  se: number;
  matches: number;
  wins: number;
  win_probability: number | null;
  throughput: Throughput | null;
}

export interface LeaderboardRanking {
  id: ID;
  recipe: RecipeSummary;
  combined_score: number | null;
  components: { objective: number | null; subjective: number | null };
  categories_available: number;
  categories_total: number;
  objective: LeaderboardObjective | null;
  subjective: LeaderboardSubjective | null;
  throughput: Throughput | null;
}

export interface LeaderboardResponse {
  suites: SuiteSummary[];
  suite: SuiteSummary | null;
  rankings: LeaderboardRanking[];
  objective: LeaderboardObjective[];
  subjective: LeaderboardSubjective[];
  pareto: {
    id: ID;
    recipe: RecipeSummary;
    x: number | null;
    y: number;
    quality_kind: string;
    quality_se: number;
    samples: number;
    measurement: Measurement | null;
    max_context: number | null;
    throughput: Throughput | null;
    frontier: boolean;
  }[];
  rating_count: number;
  objective_tasks_total: number;
  subjective_tasks_total: number;
}

export interface RateCandidate {
  empty: boolean;
  task?: { id: ID; slug: string; name: string; prompt: string };
  suite?: SuiteSummary;
  left?: { id: ID; artifact_url: string; screenshots: { name: string; url: string }[] };
  right?: { id: ID; artifact_url: string; screenshots: { name: string; url: string }[] };
  separate_artifact_origin?: boolean;
}

export interface RunPreviewTask {
  task_id: ID;
  task_key: string;
  slug: string;
  name: string;
  runner_type: string;
  available: number;
  reused: number;
  to_run: number;
}

export interface RunPreview {
  suite_id: ID;
  recipe_id: ID;
  trials_per_task: number;
  reuse_existing: boolean;
  tasks: RunPreviewTask[];
  total_trials: number;
  reused_trials: number;
  trials_to_run: number;
  tasks_to_run: number;
}
