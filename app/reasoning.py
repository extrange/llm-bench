from __future__ import annotations

import re
from typing import Any

import httpx

CANONICAL_EFFORT = "max"
EFFORT_RANK = ["max", "xhigh", "high", "medium", "low", "minimal", "none", "off"]


def _api_root(model_url: str) -> str:
    root = model_url.rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3]
    return root


def _llama_effort_from_template(template: str | None) -> str | None:
    if not template or "reasoning_effort" not in template:
        return None
    found = {
        token.lower()
        for token in re.findall(r"['\"](max|xhigh|high|medium|low|minimal|none|off)['\"]", template, re.I)
    }
    for candidate in EFFORT_RANK:
        if candidate in found:
            return candidate
    # The template consumes reasoning_effort but doesn't enumerate literals.
    return "max"


def resolve_max_effort(engine: str, model_url: str) -> dict[str, Any]:
    """Resolve canonical recipe effort=MAX to a concrete engine/model value."""
    result: dict[str, Any] = {
        "requested": CANONICAL_EFFORT,
        "mode": "none",
        "value": None,
        "supported": [],
        "source": "",
    }
    if not model_url:
        return result
    try:
        with httpx.Client(timeout=8.0) as client:
            try:
                resp = client.get(f"{model_url.rstrip('/')}/models")
                if resp.status_code == 200:
                    data = resp.json()
                    models = data.get("data") if isinstance(data, dict) else None
                    if isinstance(models, list):
                        for model in models:
                            if not isinstance(model, dict):
                                continue
                            reasoning = model.get("reasoning")
                            efforts = reasoning.get("supported_efforts") if isinstance(reasoning, dict) else None
                            if isinstance(efforts, list) and efforts:
                                efforts_str = [str(e) for e in efforts]
                                value = efforts_str[0]
                                result.update(
                                    {
                                        "mode": "top_level",
                                        "value": value,
                                        "supported": efforts_str,
                                        "source": "model capabilities",
                                    }
                                )
                                return result
            except Exception:
                pass

            if engine == "llama_cpp":
                template = None
                # Router mode requires ?model=<alias>; plain /props works for
                # single-model servers (and some router versions).
                for props_url in (
                    f"{_api_root(model_url)}/props?model=local",
                    f"{_api_root(model_url)}/props",
                ):
                    try:
                        props_resp = client.get(props_url)
                        if props_resp.status_code == 200:
                            props = props_resp.json()
                            if isinstance(props, dict) and isinstance(props.get("chat_template"), str):
                                template = props["chat_template"]
                                break
                    except Exception:
                        continue
                effort = _llama_effort_from_template(template)
                if effort:
                    result.update(
                        {
                            "mode": "chat_template_kwargs",
                            "value": effort,
                            "supported": [],
                            "source": "llama.cpp chat template",
                        }
                    )
                else:
                    # Best effort when /props is unavailable or template does not
                    # advertise effort tiers: pass the canonical value through.
                    result.update(
                        {
                            "mode": "chat_template_kwargs",
                            "value": "max",
                            "supported": [],
                            "source": "fallback",
                        }
                    )
                return result
    except Exception:
        pass
    if engine == "basalt":
        # Current Basalt models all support xhigh as their highest tier when
        # capabilities cannot be queried.
        result.update({"mode": "top_level", "value": "xhigh", "source": "fallback"})
    else:
        result.update({"mode": "chat_template_kwargs", "value": "max", "source": "fallback"})
    return result


def request_fields(resolved: dict[str, Any] | None) -> dict[str, Any]:
    if not resolved:
        return {}
    mode = resolved.get("mode")
    value = resolved.get("value")
    if not value or mode == "none":
        return {}
    if mode == "top_level":
        return {"reasoning_effort": value}
    if mode == "chat_template_kwargs":
        return {
            "reasoning_effort": value,
            "chat_template_kwargs": {"reasoning_effort": value},
        }
    return {}


def merge_request_fields(body: dict[str, Any], fields: dict[str, Any]) -> None:
    for key, value in fields.items():
        if key == "chat_template_kwargs" and isinstance(value, dict):
            existing = body.get("chat_template_kwargs")
            merged = dict(existing) if isinstance(existing, dict) else {}
            merged.update(value)
            body[key] = merged
        else:
            body[key] = value
