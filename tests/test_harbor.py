from pathlib import Path

from app.config import Settings
from app.runners.harbor import prepare_task_dir


def test_prepare_task_dir_contract(tmp_path: Path):
    settings = Settings(data_dir=tmp_path, simulate_runs=False)
    task_dir = prepare_task_dir(
        settings,
        suite_id=7,
        suite_name="web-design",
        suite_version=2,
        task_slug="coffee-shop",
        task_prompt="Build a coffee shop landing page.",
        task_config={"timeout_seconds": 900, "reasoning_effort": "high"},
    )
    instruction = (task_dir / "instruction.md").read_text()
    assert "Build a coffee shop landing page." in instruction
    assert "/workspace/dist" in instruction
    compose = (task_dir / "environment" / "docker-compose.yaml").read_text()
    assert "model-relay" in compose and "search-mcp" in compose and "browser" in compose
    task_toml = (task_dir / "task.toml").read_text()
    assert "llm-bench/web-design-v2-coffee-shop" in task_toml
    assert 'source = "/workspace/dist"' in task_toml
    assert "http://search-mcp:8000/mcp" in task_toml
    assert "http://browser:8931/mcp" in task_toml
    assert "timeout_sec = 900.0" in task_toml
    assert (task_dir / "tests" / "test.sh").exists()
