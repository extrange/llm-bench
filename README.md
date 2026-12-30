# llm-bench

Internal app for comparing self-hosted models, quants, and serving recipes on
`atlas`:

- Recipe registry with flattened model metadata, engine payload, and immutable recipes (copy to change).
- Benchmark runs: 3 independent trials per task by default; objective scoring for ARC-AGI-2 and agentic static-web tasks via Harbor + Pi + browser/search MCPs.
- Resource measurements: peak VRAM at the recipe's max configured context (default Pareto axis), standard workload profiles, host RAM, throughput, load time.
- Hosted static submissions with live sandboxed review and fixed-viewport screenshots.
- Blind pairwise rating (no login; anonymous per-browser rater identity) with Bradley–Terry/Elo per recipe + suite, plus objective and Pareto leaderboards.
- React + TypeScript SPA (`web/`) with TanStack Query/SSE live updates, dashboard, recipe template gallery/builder, and live model generation/thinking streaming.
- JSON API under `/api/v1` and a persisted event log (`events` table) with SSE streaming.

## Topology

```
browser (tailnet) ──▶ Traefik ──▶ llm-bench web (FastAPI + React SPA + SSE) ──▶ Postgres
                                      │
                                      └─ artifacts on separate origin (sandboxed iframes)
llm-bench worker ──▶ atlas helper (8090, bearer token) ──▶ model server :8080
        │                 (Basalt or llama.cpp runtime recipe)
        ├──▶ ARC chat runner (streaming OpenAI-compatible API)
        └──▶ Harbor + Pi task containers (web static tasks)
                 ├─ model-relay sidecar ──▶ atlas :8080/v1
                 │       └─ streams reasoning/content deltas ──▶ /api/v1/internal/model-events/<token>
                 ├─ search-mcp sidecar    ──▶ DeepSeek /v1/tools/{search,fetch}
                 └─ browser sidecar       (Playwright MCP, Chromium)
```

## Setup

### 1. Atlas helper (NixOS)

The module is in `extrange/nixos-config` under `hosts/atlas/options/llm-bench-agent.nix`
and replaces the default model service only while a benchmark recipe is active.
Build/switch atlas, then read the generated token:

```bash
sudo nixos-rebuild switch --flake .#atlas
ssh root@atlas cat /var/lib/llm-bench-agent/token
```

The helper exposes `GET /health`, `GET /status`, `POST /apply`,
`POST /restore`, `POST /stop` on the tailnet only (port 8090). It writes
runtime engine configs under `/var/lib/llm-bench-agent/configs`, runs Basalt as
the `basalt` user and llama.cpp as `llm-bench-model` (models cached in
`/var/lib/llm-bench-agent/llama`), and restores the Nix default unit
(`basalt.service`) after a run. **OpenCode/atlas users should be off atlas
during benchmarks**; the worker stops/restarts the model server.

### 2. Build and deploy

GitHub Actions (`.github/workflows/docker.yml`) builds the image on pushes to
`main`, tags and manual dispatches, and pushes it to
`ghcr.io/extrange/llm-bench` (`latest`, branch/tag, and `sha-*` tags).

The homelab deployment lives in the server repository under
`core/llm-bench/` and pulls that image. Create `core/llm-bench/.env` from
`.env.example` (secrets, DeepSeek key, atlas token), then from the server repo
root:

```bash
docker compose pull llm-bench llm-bench-worker
docker compose up -d llm-bench-db llm-bench llm-bench-worker
```

The stack creates `llm-bench.internal.nicholaslyz.com` (app) and
`llm-bench-artifacts.internal.nicholaslyz.com` (untrusted generated artifacts)
on the tailnet. `core/traefik/compose.yml` attaches `ts-traefik` to
`link-llm-bench-traefik`; do not run `docker compose up` directly inside
`core/llm-bench` — always use the root compose file. Starting the component
compose on its own creates a second project with duplicate Traefik routers and
the wrong network prefix. The worker mounts the Docker socket so it can run Harbor task
containers. The data directory is bind-mounted at the **same absolute path**
inside the worker (`/mnt/server/core/llm-bench/data`) because Harbor passes
those paths to the host Docker daemon for trial mounts.

For a no-atlas UI demo, set `LLM_BENCH_ATLAS_MODE=mock` and
`LLM_BENCH_SIMULATE_RUNS=1`, then run:

```bash
docker compose exec llm-bench python -m app.cli seed-demo --runs
```

### 3. Open the app

No login is required; the app is tailnet-only and allows recipe, suite, run,
measurement, and rating actions directly. Each browser gets a sticky anonymous
rater id cookie used only to attribute ratings and prevent duplicate votes.
`/login` simply redirects to `/`.

## Creating recipes

**Recipes → New recipe.** A recipe is immutable; saving the same name again
creates the next version. The **recipe payload** is the runtime engine config:

- **Basalt:** the same JSON object as `basalt.configs.<name>` in
  `nixos-config/hosts/atlas/basalt-config.nix`. Point `models[0].model` at an
  existing `.basalt` pack on atlas (the helper does not copy packs). Example
  shape:

  ```json
  {
    "version": 2,
    "models": [{
      "model": "/var/lib/basalt/models/Qwen4-35B-A3B-NVFP4.basalt",
      "alias": "local",
      "max-context": 786432,
      "kv": "int8",
      "vision": "dynamic",
      "spec": 8,
      "fit-max-tokens": true,
      "reasoning-effort": "xhigh",
      "temperature": 1.0,
      "top-p": 0.95,
      "top-k": 20,
      "max-running": 2
    }],
    "engine": {
      "resident-experts": true,
      "resident-budget-gib": 12,
      "expert-profile-save": "/var/lib/basalt/models/Qwen4-35B-A3B-NVFP4.prof",
      "conversation-cache-mib": 8192,
      "conversation-cache-disk-mib": 32768
    },
    "server": { "port": 8080, "host": "0.0.0.0", "allowed-host": "*" }
  }
  ```

- **llama.cpp:** `{"preset": { ...preset keys from hosts/atlas/llama-presets.nix... }}`.
  The helper renders a `[local]` preset and starts the llama.cpp router; models
  are fetched into `/var/lib/llm-bench-agent/llama` via the preset's `hf-repo`.
  Example:

  ```json
  {"preset": {
    "hf-repo": "unsloth/Qwen4-35B-A3B-GGUF:UD-IQ4_XS",
    "moe-cache-fit": true,
    "load-mode": "none",
    "ubatch-size": 2048,
    "ctx-size": 262144,
    "parallel": 2,
    "kv-unified": true,
    "n-gpu-layers": "all",
    "cache-type-k": "q8_0",
    "cache-type-v": "q4_0",
    "spec-type": "draft-mtp",
    "spec-draft-n-max": 2,
    "spec-draft-sampling": "probabilistic",
    "mmproj-offload": false,
    "threads": 8,
    "jinja": true
  }}
  ```

Measurements are captured automatically by the worker before a recipe's first
run if either kind is missing; there is no manual measurements tab.

- **max_context:** records VRAM/RAM/load time after loading at the configured
  context (no throughput probe and no maximal-context stress prompt). Host RAM
  is `(MemTotal - MemAvailable)` from atlas status sampled after load (not a
  continuous peak; reclaimable page cache counts as available). The profile
  measurement also samples after its probes and keeps the larger snapshot.
- **profile:** records VRAM/RAM plus separate throughput probes:
  - **prefill:** a random-character prompt (cache-busting so prefill is measured
    uncached) with a one-token cap.
  - **decode:** a fixed bundled ARC-AGI-2 puzzle (`e8686506`) with a
    long-analysis instruction and a cap of at most 10,000 output tokens. No
    EOS override is used; measurements use whatever the model actually
    generated (up to the cap), and the leaderboard/measurement views show the
    generated-token count alongside decode tok/s.

## Suites and tasks

- **One versioned benchmark suite.** The app seeds a single `benchmark` suite
  with version **`v0.1`** automatically. Only new versions under `benchmark`
  (`v0.2`, `v0.3`, …) can be created. `v0.1` is a small smoke suite with
  **2 tasks**:
  - 1 ARC-AGI-2 evaluation task (`eee78d87`, smallest public task)
  - 1 agentic web design task (`coffee-roastery-landing`)
  Each task records its own runner type, so a suite version can mix ARC and
  web tasks. Runs compare within the selected suite version.
- **Shared task library with immutable revisions.** Tasks are no longer owned
  by a suite version. A suite version stores an ordered set of task revisions
  via `suite_tasks`; the same task revision can appear in many versions.
  Editing a task in the builder creates a new immutable revision (new task
  ID), while unchanged tasks keep their revision ID. Existing trials, ratings
  and submissions stay attached to the old revision.
- **Explicit version builder.** The Suite tab is read-only per version.
  **New version** opens a builder starting from any published version where
  you select tasks from the shared library (search/filter with coverage
  badges), add a new task, edit a task as a new revision, or remove tasks.
  Publishing creates the next immutable `benchmark` version and leaves older
  versions untouched.
- **Automatic evidence reuse.** Completed trials are shared evidence for the
  same recipe and task revision across all suite versions (only the exact
  recipe and task revision must match). New runs default to reusing covered
  trials and only executing missing attempts; `reuse_existing: false` forces a
  fresh run. Run detail marks reused trials and links to their origin run.
  Leaderboards and blind ratings aggregate evidence/ratings across versions by
  the suite version's task revisions, so shared tasks don't need to be rerun.
  Deleting a run whose trials are reused by another run is blocked until the
  dependent runs are deleted.
- **ARC-AGI-2 data.** The public evaluation set (120 tasks from the official
  `arcprize/ARC-AGI-2` repo) is bundled under `seed/arc-agi-2/`; `v0.1` uses
  one of them, and imported legacy ARC/web tasks are available in the task
  library. Each ARC task embeds the puzzle JSON and uses the official prompt
  and grid-exact scoring (one request per test pair per trial). The training
  set is not bundled because it is not an evaluation set.
- **Web task library.** Built-in web task prompts (smoke, core, and creative
  sets) remain in `app/web_suites.py` and are available as selectable library
  tasks. New tasks added through the builder need only a prompt; name/slug are
  auto-derived with optional overrides. Task config may set
  `timeout_seconds`, `max_turns`, `reasoning_effort`, `max_output_tokens`,
  `context_window`, `cpus`, `memory_mb`, `storage_mb`, and an optional
  `test_script`. The harness appends a deliverable contract: build a
  self-contained static site into `/workspace/dist` with `index.html` at the
  root. Harbor collects `site/` as the submission; the verifier is trivial by
  default (subjective rating only) and runs a custom test script when supplied.
- **Simulated:** creates deterministic local HTML artifacts and optional
  objective scores for demos/tests.

A run selects one recipe and a suite version, with `trials_per_task` (default
3). Trials are independent: fresh container/agent/browser state, same harness
version. Subjective comparisons sample an attempt on each side and record
attempts.

## Agent harness details

- Harbor built-in `pi` agent at version `LLM_BENCH_HARBOR_AGENT_VERSION`
  (default `0.85.1`, required for Harbor's Pi MCP adapter), base URL
  `http://model-relay:8080/v1`, model `openai/local`.
- Sidecars per task compose:
  - `model-relay`: proxies OpenAI requests to `LLM_BENCH_MODEL_URL`.
  - `search-mcp`: MCP tools `search` and `fetch` backed by DeepSeek
    `/v1/tools/search` and `/v1/tools/fetch`. Key stays in the server-side
    sidecar; queries/results are not separately archived (Pi/Harbor trajectories
    still contain tool calls for admin debugging).
  - `browser`: `mcr.microsoft.com/playwright/mcp` with headless Chromium.
- Task containers are built from `LLM_BENCH_TASK_IMAGE` (default
  `node:24-bookworm`) with python/git/build-essential; the agent has internet
  access and can install packages. Final artifacts are expected to be
  self-contained and are rendered with external network blocked in the review
  iframe/screenshots.

**Current network caveat:** Harbor runs tasks with public egress. The model
relay and search sidecars hide internal tokens/keys, but a malicious agent
could still reach tailnet addresses it knows about unless you add an egress
policy. Do not treat this harness as a security boundary for untrusted prompts
yet; the atlas helper token and app auth remain separate.

## Frontend and live updates

The web UI is a Vite + React 19 + TypeScript SPA in `web/`, built in a Node
stage of the Dockerfile and served by FastAPI (with SPA fallback). It uses
TanStack Query for REST data and EventSource/SSE for live state.

- **Dashboard** — counts, live atlas status/GPU, active run progress, recent runs.
- **Runs** — clickable run rows with task-remaining and trial progress;
  finished runs can be deleted (removing their trials, submissions, ratings,
  events and artifact files). Deleting a recipe cascades to all its runs,
  measurements, files and ratings after confirmation. Run detail shows trial matrix, artifacts, and a
  **Model generations & thinking** panel grouped by task/trial, ordered oldest
  first, streaming reasoning/content deltas per request and auto-scrolling only
  while the viewer is at the bottom.
  Output is persisted in `events` (source=`model`) and replayed from
  `/api/v1/runs/{id}/model-events`.
- **Recipes** — searchable cards colored by model provider with bundled
  provider logos, measurements, and provider-resolved Family suggestions.
  Built-in configurations are seeded as real *not-yet-run preset recipes*
  (no template gallery). New Recipe is URL-first: paste a Hugging Face repo to
  fetch metadata, detect Basalt/GGUF, pick a quant when multiple exist, and
  autofill artifact/payload/provider fields. The builder is schema-driven with
  required/optional grouping, spinner-free numeric inputs, inline validation
  errors, and a collapsed Advanced JSON editor.
- **Suite / Rate / Leaderboard** — the Suite page lists immutable versions
  with task coverage and opens a builder for the next version (select/add/edit
  tasks). New Run selects a suite version (default current), shows a reuse
  plan for the chosen recipe, and reuses completed trials by default. Run
  detail marks reused trials and links to their source run. The rating page
  keeps the blind side-by-side sandboxed iframe flow, includes a full-screen
  artifact viewer, and defaults to the current suite version; shared task
  revisions share rating candidates.

Live model capture:
- ARC runner requests are streamed; reasoning/content deltas are written to
  `events` via `EventWriter`.
- Harbor task model traffic goes through the `model-relay` sidecar, which
  forwards SSE/JSON unchanged and batches reasoning/content/tool-call deltas to
  `/api/v1/internal/model-events/<per-trial-token>`.
- Worker/Harbor/atlas engine logs are intentionally not shown; only model
  generations/thinking and structured run/trial status events are surfaced.

API routes live under `/api/v1`: `/dashboard`, `/atlas/status`, `/recipes`,
`/recipes/{id}` (GET/PATCH/DELETE), `/recipes/schema`, `/recipes/inspect`,
`/recipes/validate`, `/model-providers`, `/tasks`, `/suites`, `/runs`,
`/runs/preview`, `/runs/{id}`, `/runs/{id}/model-events`, `/rate/next`,
`/ratings`, `/leaderboard`, and `/events` (SSE). Artifacts remain at
`/artifacts/{token}/{path}` and screenshots at `/screenshots/{token}/{name}`.

## Reviewing and ranking

- **Rate** shows two rendered submissions for the same task from different
  recipes, side by side, with randomized sides and attempt sampling, plus a
  full-screen button for each artifact. Outcome options: A better / B better /
  Tie / Both bad. The identity and metrics are not shown; votes are stored with
  the rater ID. Review requires a fresh attempt pair per rater/task, with pair
  coverage balanced by least-compared recipe pairs.
- **Leaderboard** shows a combined ranking next to per-category detail:
  objective ARC accuracy (task-weighted mean ± SE), subjective Bradley–Terry
  Elo and field win probability (ties split half; both-bad excluded; anchored
  at 1500 with approximate SE), and a fixed Pareto table/chart of quality vs
  peak VRAM at max configured context (the fixed axis; bpw is shown as recipe
  metadata). Combined score is 50% objective accuracy + 50% subjective win
  probability, shown when both exist. Decode/prefill tok/s columns are derived
  from the latest profile measurement (falling back to max-context) when
  available. Frontier points exclude missing max-context VRAM measurements.
- Artifacts are served with a strict CSP (`connect-src 'none'`, external
  resources blocked); the recommended deployment uses a separate origin plus
  `sandbox` iframe attributes. Submission URLs are unguessable but accessible
  on the tailnet to anyone who has the link.

## Development

```bash
uv sync --frozen --extra test
uv run --frozen --extra test pytest -q

# frontend dev server (proxies /api, /artifacts, /screenshots to :8000)
cd web
npm install
npm run dev
# production build
npm run build
```

Unit tests cover Bradley–Terry/Elo, Pareto, ARC parsing/scoring, model relay
streaming/ingestion, event buffering, recipe validation, v0.1 seeding, suite
version builder/shared task revisions, trial reuse and partial reuse,
task-revision isolation, mixed ARC/web runner dispatch, and an end-to-end
simulated flow through recipe/suite/run creation, worker processing with 3
trials, live model events, artifact serving, rating, measurement, and the
leaderboard. Use `python -m app.cli process-once` to run one queued job outside
the daemon.

## Known limits / next steps

- No automatic model-pack download/conversion for Basalt; llama.cpp downloads
  via its preset `hf-repo`. Artifacts are registered manually.
- Campaign scheduling is one recipe per run (no cross-recipe interleaving for
  internet time-drift balancing yet); the worker processes sequentially.
- Agentic task containers use Harbor's public network mode; add an egress
  gateway/allowlist before trusting adversarial tasks.
- Subjective web tasks use a shared verifier (trivial reward by default);
  custom objective test scripts are passed through unchanged.
- Screenshots are best-effort; if Chromium isn't available, submissions still
  review live.
- Live generation history is stored as event rows; there is no automatic
  retention/pruning yet, so very long runs can accumulate many `events` rows.
- Model streaming capture does not persist request prompts/messages, only
  model-generated reasoning/content/tool-call deltas and usage/timing meta.
