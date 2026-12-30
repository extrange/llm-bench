from __future__ import annotations

import time
from typing import Any, Protocol

import httpx


class AtlasError(RuntimeError):
    pass


class Atlas(Protocol):
    def status(self) -> dict[str, Any]: ...
    def apply(self, recipe_id: int, engine: str, payload: dict[str, Any]) -> dict[str, Any]: ...
    def restore(self) -> dict[str, Any]: ...
    def stop(self) -> dict[str, Any]: ...
    def wait_ready(self, timeout_s: float = 300.0) -> dict[str, Any]: ...


class HttpAtlas:
    def __init__(self, base_url: str, token: str, timeout_s: float = 30.0):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout_s = timeout_s
        self._client = httpx.Client(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=timeout_s,
        )

    def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            response = self._client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise AtlasError(f"atlas request failed: {exc}") from exc
        if response.status_code >= 400:
            raise AtlasError(
                f"atlas {method} {path} -> HTTP {response.status_code}: {response.text[:500]}"
            )
        data = response.json()
        if not isinstance(data, dict):
            raise AtlasError("atlas returned non-object JSON")
        return data

    def status(self) -> dict[str, Any]:
        return self._request("GET", "/status")

    def apply(self, recipe_id: int, engine: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request(
            "POST",
            "/apply",
            json={
                "recipe_id": recipe_id,
                "engine": engine,
                "payload": payload,
            },
            timeout=3600.0,
        )

    def restore(self) -> dict[str, Any]:
        return self._request("POST", "/restore", json={}, timeout=180.0)

    def stop(self) -> dict[str, Any]:
        return self._request("POST", "/stop", json={}, timeout=180.0)

    def wait_ready(self, timeout_s: float = 300.0) -> dict[str, Any]:
        deadline = time.monotonic() + timeout_s
        last: dict[str, Any] = {}
        while time.monotonic() < deadline:
            last = self.status()
            if last.get("model_ready"):
                return last
            if last.get("last_apply_error"):
                raise AtlasError(str(last["last_apply_error"]))
            time.sleep(1.0)
        raise AtlasError(f"model did not become ready within {timeout_s}s: {last}")


class MockAtlas:
    """Deterministic in-memory atlas for local demos and tests."""

    def __init__(self) -> None:
        self.current: dict[str, Any] = {}
        self.applied_at: float | None = None

    def status(self) -> dict[str, Any]:
        loaded = bool(self.current)
        gpu_used = 7800 if loaded else 310
        return {
            "ok": True,
            "current": self.current,
            "model_ready": loaded,
            "units": {"llm-bench-model.service": "active" if loaded else "inactive"},
            "gpu": {
                "name": "Mock RTX 4070 Ti SUPER",
                "memory_used_mb": gpu_used,
                "memory_total_mb": 16384,
                "utilization_pct": 0 if not loaded else 2,
                "power_w": 35 if not loaded else 70,
            },
            "memory": {"mem_total_kb": 32768000, "mem_available_kb": 14400000},
        }

    def apply(self, recipe_id: int, engine: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.current = {
            "recipe_id": recipe_id,
            "engine": engine,
            "payload": payload,
            "applied_at": time.time(),
        }
        self.applied_at = time.time()
        return self.status()

    def restore(self) -> dict[str, Any]:
        self.current = {}
        return self.status()

    def stop(self) -> dict[str, Any]:
        self.current = {}
        return self.status()

    def wait_ready(self, timeout_s: float = 300.0) -> dict[str, Any]:
        return self.status()


def build_atlas(settings: Any) -> Atlas:
    if settings.atlas_mode == "mock":
        return MockAtlas()
    if not settings.atlas_url:
        raise AtlasError("LLM_BENCH_ATLAS_URL is not configured")
    return HttpAtlas(settings.atlas_url, settings.atlas_token)


def extract_max_context(engine: str, payload: dict[str, Any]) -> int | None:
    try:
        if engine == "basalt":
            models = payload.get("models") or []
            if models:
                value = models[0].get("max-context")
                return int(value) if value is not None else None
        elif engine == "llama_cpp":
            preset = payload.get("preset", payload)
            value = preset.get("ctx-size")
            return int(value) if value is not None else None
    except (TypeError, ValueError, AttributeError):
        return None
    return None
