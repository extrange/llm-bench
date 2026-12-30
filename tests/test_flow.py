import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from app import models
from app.atlas import MockAtlas
from app.config import Settings
from app.main import create_app
from app.worker import process_one


def make_settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        data_dir=tmp_path,
        atlas_mode="mock",
        simulate_runs=True,
        capture_screenshots=False,
    )


def test_end_to_end_simulated_flow(tmp_path: Path):
    app = create_app(make_settings(tmp_path))
    client = TestClient(app)

    # No login required.
    assert client.get("/").status_code == 200
    assert client.get("/login", follow_redirects=False).status_code == 303
    assert client.get("/api/v1/dashboard").status_code == 200

    # No built-in templates, presets, or template endpoints remain.
    assert client.get("/api/v1/recipes").json()["recipes"] == []
    assert client.get("/api/v1/recipe-templates").status_code == 404

    # A single small v0.1 benchmark suite (1 ARC + 1 web task) is seeded on startup.
    suites = client.get("/api/v1/suites").json()["suites"]
    assert len(suites) == 1
    v01 = suites[0]
    assert v01["label"] == "v0.1" and v01["is_current"] is True
    assert v01["task_count"] == 2
    assert v01["task_types"] == {"arc": 1, "agentic": 1}
    v01_detail = client.get(f"/api/v1/suites/{v01['id']}").json()
    assert len(v01_detail["tasks"]) == 2
    by_runner = {t["runner_type"]: t for t in v01_detail["tasks"]}
    assert set(by_runner) == {"arc", "agentic"}
    assert "config" not in by_runner["arc"]
    assert "config" in by_runner["agentic"]

    # Create two recipes.
    recipe_ids = []
    for name, quant in [("r-iq4", "IQ4_XS"), ("r-q8", "Q8_0")]:
        r = client.post(
            "/api/v1/recipes",
            json={
                "name": name,
                "engine": "llama_cpp",
                "description": "test recipe",
                "model": {"family": "Qwen4-35B-A3B", "format": "gguf", "quant": quant, "bpw": 4.5 if quant == "IQ4_XS" else 8.5},
                "payload": {"preset": {"hf-repo": "org/model-GGUF:Q4", "ctx-size": 262144}},
            },
        )
        assert r.status_code == 200, r.text
        recipe_ids.append(r.json()["id"])

    # Validation endpoint.
    v = client.post("/api/v1/recipes/validate", json={"engine": "basalt", "payload": {"models": [{"model": "/x"}]}}).json()
    assert v["valid"] is True and v["derived"]["max_context"] is None
    bad = client.post("/api/v1/recipes/validate", json={"engine": "llama_cpp", "payload": {}}).json()
    assert bad["valid"] is False

    # Provider catalog and logos are available; provider metadata resolves from family.
    providers = client.get("/api/v1/model-providers").json()["providers"]
    assert {p["id"] for p in providers} >= {"qwen", "meta", "nvidia"}
    qwen_recipe = next(r for r in client.get("/api/v1/recipes").json()["recipes"] if r["name"] == "r-iq4")
    assert qwen_recipe["model"]["provider"]["id"] == "qwen"
    assert qwen_recipe["reasoning_effort"] == "max"
    assert "version" not in qwen_recipe and "runtime_version" not in qwen_recipe
    assert client.get("/api/v1/model-providers/qwen/logo.svg").status_code == 200

    # Recipe validation schema is available and matches backend validation.
    schema = client.get("/api/v1/recipes/schema?engine=llama_cpp").json()
    assert schema["default_payload"]["preset"]
    assert any(f["path"][-1] == "hf-repo" for f in schema["fields"])
    assert client.post(
        "/api/v1/recipes/validate",
        json={"engine": "llama_cpp", "payload": {"preset": {"hf-repo": "org/m:Q4", "threads": 0}}},
    ).json()["valid"] is False

    # Create a custom suite version with two simulated tasks.
    created = client.post(
        "/api/v1/suites",
        json={
            "description": "simulated demo",
            "manifest": {},
            "tasks": [
                {"prompt": "Build site 0", "runner_type": "simulated", "config": {}},
                {"prompt": "Build site 1", "runner_type": "simulated", "config": {}},
            ],
        },
    )
    assert created.status_code == 200, created.text
    suite = created.json()
    assert suite["label"] == "v0.2" and suite["is_current"] is True
    suite_id = suite["id"]
    assert [t["slug"] for t in suite["tasks"]] == ["build-site-0", "build-site-1"]
    assert [t["name"] for t in suite["tasks"]] == ["Build site 0", "Build site 1"]

    # Queue two runs, then process them with a mock atlas.
    run_ids = []
    for rid in recipe_ids:
        r = client.post(
            "/api/v1/runs",
            json={"recipe_id": rid, "suite_id": suite_id, "trials_per_task": 3, "harness_version": "test-harness", "settings": {}},
        )
        assert r.status_code == 200, r.text
        run_ids.append(r.json()["id"])
    settings = app.state.settings
    atlas = MockAtlas()
    # Active/queued runs cannot be deleted.
    assert client.delete(f"/api/v1/runs/{run_ids[0]}").status_code == 409
    for _ in range(2):
        with app.state.sessionmaker() as s:
            assert process_one(s, settings, atlas) is True

    detail = client.get(f"/api/v1/runs/{run_ids[0]}").json()
    assert detail["run"]["status"] == "completed"
    assert len(detail["trials"]) == 6
    assert all(t["status"] == "completed" for t in detail["trials"])
    progress = detail["run"]["progress"]
    assert progress["total_tasks"] == 2
    assert progress["finished_tasks"] == 2
    assert progress["remaining_tasks"] == 0
    assert progress["total_trials"] == 6
    assert progress["terminal_trials"] == 6
    assert progress["completed_trials"] == 6
    listed_run = next(r for r in client.get("/api/v1/runs").json()["runs"] if r["id"] == run_ids[0])
    assert listed_run["progress"]["remaining_tasks"] == 0
    assert all(t["submission"] for t in detail["trials"])
    # Simulated model generation events exist and are returned in order.
    events_resp = client.get(f"/api/v1/runs/{run_ids[0]}/model-events").json()
    kinds = {e["kind"] for e in events_resp["events"]}
    assert "model.reasoning" in kinds and "model.content" in kinds
    assert any(e["data"].get("text") for e in events_resp["events"])

    # Internal model-event ingestion for a trial token.
    with app.state.sessionmaker() as s:
        trial = s.scalar(select(models.Trial).where(models.Trial.run_id == run_ids[0]))
        token = "test-ingest-token"
        s.add(models.TrialIngestToken(trial_id=trial.id, token=token))
        s.commit()
        trial_run_id = trial.run_id
    r = client.post(
        f"/api/v1/internal/model-events/{token}",
        json={"events": [{"kind": "model.reasoning", "request_id": "req-1", "text": "hmm"}, {"kind": "model.content", "request_id": "req-1", "text": "answer"}]},
    )
    assert r.status_code == 200 and r.json()["count"] == 2
    ingested = client.get(f"/api/v1/runs/{trial_run_id}/model-events").json()["events"]
    assert any(e["request_id"] == "req-1" and e["data"].get("text") == "answer" for e in ingested)

    # Artifact and CSP.
    sub = detail["trials"][0]["submission"]
    art = client.get(sub["artifact_url"])
    assert art.status_code == 200
    assert "connect-src 'none'" in art.headers["content-security-policy"]
    assert client.get(f"/artifacts/{sub['token']}/..%2Ftest.db").status_code == 404

    # Ratings are scoped to one suite version (default: current version).
    nxt = client.get(f"/api/v1/rate/next?suite_id={suite_id}").json()
    assert nxt["empty"] is False
    assert "recipe" not in nxt["left"]
    r = client.post(
        "/api/v1/ratings",
        json={"left_submission_id": nxt["left"]["id"], "right_submission_id": nxt["right"]["id"], "outcome": "left", "comment": "better"},
    )
    assert r.status_code == 200, r.text
    # Duplicate comparison from the same browser is rejected.
    dup = client.post(
        "/api/v1/ratings",
        json={"left_submission_id": nxt["left"]["id"], "right_submission_id": nxt["right"]["id"], "outcome": "right"},
    )
    assert dup.status_code == 409

    # Missing profile/max-context measurements are captured automatically before the run.
    for rid in recipe_ids:
        recipe_resp = client.get(f"/api/v1/recipes/{rid}").json()
        kinds = {m["kind"] for m in recipe_resp["measurements"]}
        assert kinds == {"max_context", "profile"}
        assert all(m["peak_vram_mb"] == 7800 for m in recipe_resp["measurements"])

    lb = client.get(f"/api/v1/leaderboard?suite_id={suite_id}").json()
    assert len(lb["subjective"]) >= 2
    assert lb["pareto"]
    assert client.get(f"/api/v1/suites/{suite_id}").json()["task_count"] == 2

    # Delete a completed run: trials, submissions, ratings, events and files go with it.
    sub_token = detail["trials"][0]["submission"]["token"]
    assert (tmp_path / "submissions" / sub_token).exists()
    deleted = client.delete(f"/api/v1/runs/{run_ids[0]}")
    assert deleted.status_code == 200, deleted.text
    assert client.get(f"/api/v1/runs/{run_ids[0]}").status_code == 404
    assert all(r["id"] != run_ids[0] for r in client.get("/api/v1/runs").json()["runs"])
    assert not (tmp_path / "submissions" / sub_token).exists()
    with app.state.sessionmaker() as s:
        assert s.scalars(select(models.Trial).where(models.Trial.run_id == run_ids[0])).all() == []
        assert s.scalars(select(models.Event).where(models.Event.run_id == run_ids[0])).all() == []
        assert s.scalars(select(models.Rating)).all() == []


def test_suite_versioning_and_mixed_run(tmp_path: Path):
    app = create_app(make_settings(tmp_path))
    client = TestClient(app)

    suites = client.get("/api/v1/suites").json()["suites"]
    assert len(suites) == 1
    v01 = suites[0]
    assert v01["label"] == "v0.1"
    assert v01["task_count"] == 2
    assert v01["task_types"] == {"arc": 1, "agentic": 1}
    v01_detail = client.get(f"/api/v1/suites/{v01['id']}").json()
    assert all("task_key" in t and t["revision"] == 1 for t in v01_detail["tasks"])
    arc_task = next(t for t in v01_detail["tasks"] if t["runner_type"] == "arc")
    web_task = next(t for t in v01_detail["tasks"] if t["runner_type"] == "agentic")

    # Shared task library exposes the task revisions.
    library = client.get("/api/v1/tasks").json()["tasks"]
    assert {t["task_key"] for t in library} == {arc_task["task_key"], web_task["task_key"]}
    assert all(t["coverage"]["versions"] == 1 for t in library)

    # Creating a new version from selected existing tasks plus a new task.
    created = client.post(
        "/api/v1/suites",
        json={
            "description": "adds a tiny web task",
            "manifest": {"agentic": {"max_turns": 120}},
            "tasks": [
                {"task_id": arc_task["id"]},
                {"task_id": web_task["id"]},
                {"prompt": "Build a small test page", "config": {}},
            ],
        },
    )
    assert created.status_code == 200, created.text
    v02 = created.json()
    v02_id = v02["id"]
    assert v02["label"] == "v0.2" and v02["is_current"] is True
    assert v02["task_count"] == 3
    # Existing task revisions are shared, not copied.
    assert v02["tasks"][0]["id"] == arc_task["id"]
    assert v02["tasks"][1]["id"] == web_task["id"]
    added_task = v02["tasks"][2]
    assert added_task["slug"] == "build-a-small-test-page"
    old = client.get(f"/api/v1/suites/{v01['id']}").json()
    assert old["task_count"] == 2 and old["is_current"] is False

    # Editing a task creates a new immutable revision; old versions keep the old revision.
    edited = client.post(
        "/api/v1/suites",
        json={
            "description": "renames the web task",
            "manifest": v02["manifest"],
            "tasks": [
                {"task_id": arc_task["id"]},
                {
                    "based_on_task_id": web_task["id"],
                    "name": "renamed web task",
                    "slug": web_task["slug"],
                    "prompt": web_task["prompt"],
                    "runner_type": "agentic",
                    "config": web_task["config"],
                },
                {"task_id": added_task["id"]},
            ],
        },
    )
    assert edited.status_code == 200, edited.text
    v03 = edited.json()
    v03_id = v03["id"]
    assert v03["label"] == "v0.3"
    edited_web = next(t for t in v03["tasks"] if t["task_key"] == web_task["task_key"])
    assert edited_web["id"] != web_task["id"]
    assert edited_web["revision"] == 2
    assert edited_web["name"] == "renamed web task"
    assert next(t for t in v02["tasks"] if t["task_key"] == web_task["task_key"])["name"] == web_task["name"]
    assert next(t for t in client.get(f"/api/v1/suites/{v01['id']}").json()["tasks"] if t["task_key"] == web_task["task_key"])["id"] == web_task["id"]

    # Removing a task creates another version with only the selected tasks.
    removed = client.post(
        "/api/v1/suites",
        json={
            "description": "back to the original two tasks",
            "manifest": {},
            "tasks": [{"task_id": arc_task["id"]}, {"task_id": web_task["id"]}],
        },
    )
    assert removed.status_code == 200, removed.text
    v04 = removed.json()
    v04_id = v04["id"]
    assert v04["label"] == "v0.4" and v04["task_count"] == 2

    # Validation failures for malformed versions.
    assert client.post("/api/v1/suites", json={"tasks": []}).status_code == 400
    assert client.post(
        "/api/v1/suites",
        json={"tasks": [{"task_id": arc_task["id"]}, {"task_id": arc_task["id"]}]},
    ).status_code == 400

    listed = client.get("/api/v1/suites").json()["suites"]
    assert [s["label"] for s in listed] == ["v0.4", "v0.3", "v0.2", "v0.1"]
    assert [s["is_current"] for s in listed] == [True, False, False, False]

    # Library shows the latest revision only.
    library = client.get("/api/v1/tasks").json()["tasks"]
    latest_web = next(t for t in library if t["task_key"] == web_task["task_key"])
    assert latest_web["revision"] == 2 and latest_web["name"] == "renamed web task"

    # A run without suite_id targets the current version; mixed runner types work.
    recipe = client.post(
        "/api/v1/recipes",
        json={
            "name": "mixed-r",
            "engine": "llama_cpp",
            "model": {"family": "Qwen4-35B-A3B", "format": "gguf", "quant": "Q4"},
            "payload": {"preset": {"hf-repo": "org/m:Q4", "ctx-size": 131072}},
        },
    ).json()
    run = client.post(
        "/api/v1/runs",
        json={"recipe_id": recipe["id"], "trials_per_task": 1, "harness_version": "test", "settings": {}},
    )
    assert run.status_code == 200, run.text
    run_body = run.json()
    assert run_body["suite_id"] == v04_id
    assert run_body["suite"]["label"] == "v0.4"
    assert run_body["reuse_existing"] is True

    settings = app.state.settings
    with app.state.sessionmaker() as s:
        assert process_one(s, settings, MockAtlas()) is True
    detail = client.get(f"/api/v1/runs/{run_body['id']}").json()
    assert detail["run"]["status"] == "completed"
    trials = detail["trials"]
    assert len(trials) == 2
    assert all(not t["reused"] for t in trials)
    by_type = {t["task"]["runner_type"]: t for t in trials}
    assert set(by_type) == {"arc", "agentic"}
    assert by_type["arc"]["status"] == "completed"
    assert by_type["arc"]["objective_score"] is not None
    assert by_type["arc"]["submission"] is None
    assert by_type["agentic"]["status"] == "completed"
    assert by_type["agentic"]["submission"] is not None

    # Leaderboard defaults to the current version.
    lb = client.get("/api/v1/leaderboard").json()
    assert lb["suite"]["id"] == v04_id


def test_suite_reuse_trials_and_ratings(tmp_path: Path):
    app = create_app(make_settings(tmp_path))
    client = TestClient(app)

    v01 = client.get("/api/v1/suites").json()["suites"][0]
    v01_detail = client.get(f"/api/v1/suites/{v01['id']}").json()
    task_ids = [t["id"] for t in v01_detail["tasks"]]

    recipe_a = client.post(
        "/api/v1/recipes",
        json={
            "name": "reuse-a",
            "engine": "llama_cpp",
            "model": {"family": "Qwen4-35B-A3B", "format": "gguf", "quant": "Q4"},
            "payload": {"preset": {"hf-repo": "org/a:Q4", "ctx-size": 131072}},
        },
    ).json()
    recipe_b = client.post(
        "/api/v1/recipes",
        json={
            "name": "reuse-b",
            "engine": "llama_cpp",
            "model": {"family": "Qwen4-35B-A3B", "format": "gguf", "quant": "Q5"},
            "payload": {"preset": {"hf-repo": "org/b:Q5", "ctx-size": 131072}},
        },
    ).json()
    settings = app.state.settings
    atlas = MockAtlas()

    # First run for recipe A on v0.1: executes 2 trials for each of the 2 tasks.
    run1_resp = client.post(
        "/api/v1/runs",
        json={"recipe_id": recipe_a["id"], "suite_id": v01["id"], "trials_per_task": 2, "harness_version": "test", "settings": {}},
    )
    assert run1_resp.status_code == 200, run1_resp.text
    run1_id = run1_resp.json()["id"]
    with app.state.sessionmaker() as s:
        assert process_one(s, settings, atlas) is True
    detail1 = client.get(f"/api/v1/runs/{run1_id}").json()
    assert detail1["run"]["status"] == "completed"
    assert len(detail1["trials"]) == 4
    assert detail1["run"]["progress"]["reused_trials"] == 0

    # Another recipe B on v0.1 for subjective ratings.
    run_b = client.post(
        "/api/v1/runs",
        json={"recipe_id": recipe_b["id"], "suite_id": v01["id"], "trials_per_task": 1, "harness_version": "test", "settings": {}},
    )
    assert run_b.status_code == 200, run_b.text
    with app.state.sessionmaker() as s:
        assert process_one(s, settings, atlas) is True

    # Rate one shared web task comparison.
    nxt = client.get(f"/api/v1/rate/next?suite_id={v01['id']}").json()
    assert nxt["empty"] is False
    rating = client.post(
        "/api/v1/ratings",
        json={"left_submission_id": nxt["left"]["id"], "right_submission_id": nxt["right"]["id"], "outcome": "left"},
    )
    assert rating.status_code == 200, rating.text

    # v0.2 selects the exact same task revisions.
    v02 = client.post(
        "/api/v1/suites",
        json={"description": "same tasks", "manifest": {}, "tasks": [{"task_id": tid} for tid in task_ids]},
    ).json()
    v02_id = v02["id"]

    # Preview shows all recipe A trials can be reused.
    preview = client.get(
        f"/api/v1/runs/preview?recipe_id={recipe_a['id']}&suite_id={v02_id}&trials_per_task=2&reuse_existing=true"
    ).json()
    assert preview["reused_trials"] == 4 and preview["trials_to_run"] == 0 and preview["tasks_to_run"] == 0

    # Queueing against v0.2 reuses recipe A's v0.1 trials and executes nothing.
    run2_resp = client.post(
        "/api/v1/runs",
        json={"recipe_id": recipe_a["id"], "suite_id": v02_id, "trials_per_task": 2, "harness_version": "test", "settings": {}},
    )
    assert run2_resp.status_code == 200, run2_resp.text
    run2_id = run2_resp.json()["id"]
    with app.state.sessionmaker() as s:
        assert process_one(s, settings, atlas) is True
    detail2 = client.get(f"/api/v1/runs/{run2_id}").json()
    assert detail2["run"]["status"] == "completed"
    assert len(detail2["trials"]) == 4
    assert all(t["reused"] and t["reused_from_run_id"] == run1_id and t["status"] == "completed" for t in detail2["trials"])
    progress2 = detail2["run"]["progress"]
    assert progress2["reused_trials"] == 4
    assert progress2["completed_trials"] == 4
    assert progress2["terminal_trials"] == 4
    assert progress2["finished_tasks"] == 2 and progress2["remaining_tasks"] == 0
    with app.state.sessionmaker() as s:
        assert s.scalars(select(models.Trial).where(models.Trial.run_id == run2_id)).all() == []
        links = s.scalars(select(models.RunReusedTrial).where(models.RunReusedTrial.run_id == run2_id)).all()
        assert len(links) == 4
        # Measurements are not rerun for a fully reused run.
        assert len(s.scalars(select(models.RecipeMeasurement).where(models.RecipeMeasurement.recipe_id == recipe_a["id"])).all()) == 2

    # Leaderboard for v0.2 uses shared evidence and shared ratings for the same task revisions.
    lb = client.get(f"/api/v1/leaderboard?suite_id={v02_id}").json()
    assert {r["recipe"]["name"] for r in lb["objective"]} == {"reuse-a", "reuse-b"}
    by_obj = {r["recipe"]["name"]: r for r in lb["objective"]}
    assert by_obj["reuse-a"]["n_trials"] == 2
    assert by_obj["reuse-b"]["n_trials"] == 1
    assert lb["rating_count"] == 1
    assert {r["recipe"]["name"] for r in lb["subjective"]} == {"reuse-a", "reuse-b"}

    # Original run cannot be deleted while its trials are reused by another run.
    assert client.delete(f"/api/v1/runs/{run1_id}").status_code == 409
    assert client.delete(f"/api/v1/runs/{run2_id}").status_code == 200
    assert client.get(f"/api/v1/runs/{run1_id}").json()["run"]["status"] == "completed"

    # Explicit fresh run bypasses reuse.
    run3 = client.post(
        "/api/v1/runs",
        json={"recipe_id": recipe_a["id"], "suite_id": v02_id, "trials_per_task": 1, "harness_version": "test", "settings": {}, "reuse_existing": False},
    )
    assert run3.status_code == 200, run3.text
    with app.state.sessionmaker() as s:
        assert process_one(s, settings, atlas) is True
    detail3 = client.get(f"/api/v1/runs/{run3.json()['id']}").json()
    assert detail3["run"]["progress"]["reused_trials"] == 0
    assert len(detail3["trials"]) == 2 and all(not t["reused"] for t in detail3["trials"])


def test_partial_reuse_and_task_revision(tmp_path: Path):
    app = create_app(make_settings(tmp_path))
    client = TestClient(app)
    settings = app.state.settings
    atlas = MockAtlas()

    v01 = client.get("/api/v1/suites").json()["suites"][0]
    v01_detail = client.get(f"/api/v1/suites/{v01['id']}").json()
    arc_task = next(t for t in v01_detail["tasks"] if t["runner_type"] == "arc")
    web_task = next(t for t in v01_detail["tasks"] if t["runner_type"] == "agentic")
    recipe = client.post(
        "/api/v1/recipes",
        json={
            "name": "partial-reuse",
            "engine": "llama_cpp",
            "model": {"family": "Qwen4-35B-A3B", "format": "gguf", "quant": "Q6"},
            "payload": {"preset": {"hf-repo": "org/m:Q6", "ctx-size": 131072}},
        },
    ).json()

    # First run executes 1 trial per task.
    run1 = client.post(
        "/api/v1/runs",
        json={"recipe_id": recipe["id"], "suite_id": v01["id"], "trials_per_task": 1, "harness_version": "test", "settings": {}},
    ).json()
    with app.state.sessionmaker() as s:
        assert process_one(s, settings, atlas) is True
    assert client.get(f"/api/v1/runs/{run1['id']}").json()["run"]["status"] == "completed"

    # Same suite requests 3 trials per task: reuse 1, execute 2.
    run2 = client.post(
        "/api/v1/runs",
        json={"recipe_id": recipe["id"], "suite_id": v01["id"], "trials_per_task": 3, "harness_version": "test", "settings": {}},
    ).json()
    with app.state.sessionmaker() as s:
        assert process_one(s, settings, atlas) is True
    detail = client.get(f"/api/v1/runs/{run2['id']}").json()
    assert detail["run"]["status"] == "completed"
    assert len(detail["trials"]) == 6
    assert sum(1 for t in detail["trials"] if t["reused"]) == 2
    assert sum(1 for t in detail["trials"] if not t["reused"]) == 4
    assert detail["run"]["progress"]["reused_trials"] == 2
    assert detail["run"]["progress"]["total_trials"] == 6
    assert detail["run"]["progress"]["completed_trials"] == 6

    # Editing the web task creates a new revision; old ARC evidence is reused, new web revision runs fresh.
    v02 = client.post(
        "/api/v1/suites",
        json={
            "description": "edited web task",
            "manifest": {},
            "tasks": [
                {"task_id": arc_task["id"]},
                {
                    "based_on_task_id": web_task["id"],
                    "name": "edited web task",
                    "slug": web_task["slug"],
                    "prompt": web_task["prompt"] + "\nExtra requirement.",
                    "runner_type": "agentic",
                    "config": web_task["config"],
                },
            ],
        },
    ).json()
    v02_id = v02["id"]
    run3 = client.post(
        "/api/v1/runs",
        json={"recipe_id": recipe["id"], "suite_id": v02_id, "trials_per_task": 1, "harness_version": "test", "settings": {}},
    ).json()
    with app.state.sessionmaker() as s:
        assert process_one(s, settings, atlas) is True
    detail3 = client.get(f"/api/v1/runs/{run3['id']}").json()
    assert detail3["run"]["status"] == "completed"
    assert len(detail3["trials"]) == 2
    by_type = {t["task"]["runner_type"]: t for t in detail3["trials"]}
    assert by_type["arc"]["reused"] is True
    assert by_type["agentic"]["reused"] is False
    assert by_type["agentic"]["task"]["revision"] == 2
    assert detail3["run"]["progress"]["reused_trials"] == 1

def test_leaderboard_combined_score_and_throughput(tmp_path: Path):
    app = create_app(make_settings(tmp_path))
    client = TestClient(app)

    recipe_ids = []
    for name in ("score-a", "score-b"):
        r = client.post(
            "/api/v1/recipes",
            json={
                "name": name,
                "engine": "llama_cpp",
                "model": {"family": "Qwen4-35B-A3B", "format": "gguf", "quant": "Q4"},
                "payload": {"preset": {"hf-repo": "org/model:Q4", "ctx-size": 131072}},
            },
        )
        assert r.status_code == 200, r.text
        recipe_ids.append(r.json()["id"])

    # Queue against the current mixed suite: 1 ARC objective task + 1 web task.
    run_ids = []
    for rid in recipe_ids:
        r = client.post(
            "/api/v1/runs",
            json={"recipe_id": rid, "trials_per_task": 1, "harness_version": "test", "settings": {}},
        )
        assert r.status_code == 200, r.text
        run_ids.append(r.json()["id"])

    settings = app.state.settings
    atlas = MockAtlas()
    for _ in range(2):
        with app.state.sessionmaker() as s:
            assert process_one(s, settings, atlas) is True

    # Provide one blind rating so Bradley-Terry has two players.
    nxt = client.get("/api/v1/rate/next").json()
    assert nxt["empty"] is False
    rating_resp = client.post(
        "/api/v1/ratings",
        json={
            "left_submission_id": nxt["left"]["id"],
            "right_submission_id": nxt["right"]["id"],
            "outcome": "left",
            "comment": "",
        },
    )
    assert rating_resp.status_code == 200, rating_resp.text

    # Add throughput measurements: profile for one recipe, max-context fallback for the other.
    with app.state.sessionmaker() as s:
        s.add(
            models.RecipeMeasurement(
                recipe_id=recipe_ids[0],
                kind="profile",
                label="standard",
                prefill_tps=111.5,
                decode_tps=55.25,
            )
        )
        s.add(
            models.RecipeMeasurement(
                recipe_id=recipe_ids[1],
                kind="max_context",
                label="max-context",
                prefill_tps=222.0,
                decode_tps=77.0,
            )
        )
        s.commit()

    lb = client.get("/api/v1/leaderboard").json()
    assert lb["suite"]["label"] == "v0.1"
    assert lb["objective_tasks_total"] == 1
    assert lb["subjective_tasks_total"] == 1
    assert len(lb["objective"]) == 2
    assert all(o["total_tasks"] == 1 and o["n_tasks"] == 1 and o["n_trials"] == 1 for o in lb["objective"])
    assert len(lb["subjective"]) == 2
    win_probs = [s["win_probability"] for s in lb["subjective"]]
    assert all(0.0 < p < 1.0 for p in win_probs)
    assert abs(sum(win_probs) - 1.0) < 1e-9
    assert lb["subjective"][0]["win_probability"] > lb["subjective"][1]["win_probability"]
    assert len(lb["rankings"]) == 2
    for row in lb["rankings"]:
        assert row["categories_available"] == 2
        assert row["combined_score"] is not None
        expected = 0.5 * row["components"]["objective"] + 0.5 * row["components"]["subjective"]
        assert abs(row["combined_score"] - expected) < 1e-9
        if row["recipe"]["id"] == recipe_ids[0]:
            assert row["throughput"]["decode_tps"] == 55.25
            assert row["throughput"]["prefill_tps"] == 111.5
            assert row["throughput"]["decode_source"] == "profile"
        else:
            assert row["throughput"]["decode_tps"] == 77.0
            assert row["throughput"]["prefill_tps"] == 222.0
            assert row["throughput"]["decode_source"] == "max_context"
    assert all(p["throughput"] is not None for p in lb["pareto"])


def test_recipe_immutability_and_delete_cascade(tmp_path: Path):
    app = create_app(make_settings(tmp_path))
    client = TestClient(app)

    body = {
        "name": "lifecycle-recipe",
        "engine": "llama_cpp",
        "description": "initial",
        "model": {"family": "Qwen4-35B-A3B", "format": "gguf", "quant": "Q4_K_M"},
        "payload": {"preset": {"hf-repo": "org/model:Q4_K_M", "ctx-size": 131072}},
    }
    created = client.post("/api/v1/recipes", json=body)
    assert created.status_code == 200, created.text
    recipe = created.json()
    recipe_id = recipe["id"]
    assert recipe["name"] == "lifecycle-recipe"
    assert recipe["reasoning_effort"] == "max"
    assert recipe["model"]["family"] == "Qwen4-35B-A3B"
    assert "version" not in recipe and "runtime_version" not in recipe
    assert client.get("/api/v1/artifacts").status_code == 404

    # Duplicate names are rejected instead of creating a new version.
    dup = client.post("/api/v1/recipes", json=body)
    assert dup.status_code == 409

    # Only name and description can change.
    patched = client.patch(f"/api/v1/recipes/{recipe_id}", json={"name": "renamed-recipe", "description": "changed"})
    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "renamed-recipe"
    assert patched.json()["description"] == "changed"
    ignored = client.patch(f"/api/v1/recipes/{recipe_id}", json={"payload": {"preset": {"hf-repo": "evil"}}})
    assert ignored.status_code == 200
    assert ignored.json()["payload"]["preset"]["hf-repo"] == "org/model:Q4_K_M"

    # Queue a run; recipe deletion is blocked while it is active.
    run = client.post(
        "/api/v1/runs",
        json={"recipe_id": recipe_id, "trials_per_task": 1, "harness_version": "test", "settings": {}},
    )
    assert run.status_code == 200, run.text
    run_id = run.json()["id"]
    assert client.delete(f"/api/v1/recipes/{recipe_id}").status_code == 409

    settings = app.state.settings
    with app.state.sessionmaker() as s:
        assert process_one(s, settings, MockAtlas()) is True
    assert client.get(f"/api/v1/runs/{run_id}").json()["run"]["status"] == "completed"
    sub_token = next(t["submission"]["token"] for t in client.get(f"/api/v1/runs/{run_id}").json()["trials"] if t["submission"])
    assert (tmp_path / "submissions" / sub_token).exists()

    deleted = client.delete(f"/api/v1/recipes/{recipe_id}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["runs_deleted"] == 1
    assert client.get(f"/api/v1/recipes/{recipe_id}").status_code == 404
    assert client.get(f"/api/v1/runs/{run_id}").status_code == 404
    assert not (tmp_path / "submissions" / sub_token).exists()
    with app.state.sessionmaker() as s:
        assert s.scalars(select(models.RecipeMeasurement)).all() == []
        assert s.scalars(select(models.Trial)).all() == []
        assert s.scalars(select(models.Submission)).all() == []
