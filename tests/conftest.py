import os
import tempfile

# app.main creates a module-level FastAPI app on import; keep its side effects
# out of the repository working tree.
os.environ.setdefault("LLM_BENCH_DATA_DIR", tempfile.mkdtemp(prefix="llm-bench-test-"))
os.environ.setdefault("LLM_BENCH_ATLAS_MODE", "mock")
os.environ.setdefault("LLM_BENCH_SIMULATE_RUNS", "1")
os.environ.setdefault("LLM_BENCH_CAPTURE_SCREENSHOTS", "0")
