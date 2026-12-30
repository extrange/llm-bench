from __future__ import annotations

from typing import Any

from .atlas import extract_max_context


def _field(
    path: list[str | int],
    label: str,
    *,
    type: str = "string",
    group: str = "model",
    required: bool = False,
    options: list[str] | None = None,
    suggestions: list[str] | None = None,
    min: float | None = None,
    max: float | None = None,
    unit: str | None = None,
    help: str = "",
    required_unless: list[str | int] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "path": path,
        "label": label,
        "type": type,
        "group": group,
        "required": required,
        "help": help,
    }
    if options is not None:
        out["options"] = options
    if suggestions is not None:
        out["suggestions"] = suggestions
    if min is not None:
        out["min"] = min
    if max is not None:
        out["max"] = max
    if unit:
        out["unit"] = unit
    if required_unless is not None:
        out["required_unless"] = required_unless
    return out


BASALT_FIELDS: list[dict[str, Any]] = [
    _field(["models", 0, "model"], "Model path", group="required", required=True, help="Path on atlas, e.g. /var/lib/basalt/models/Model.basalt"),
    _field(["models", 0, "alias"], "Alias", group="model", suggestions=["local"], help="Serving alias; recipes normally use local."),
    _field(["models", 0, "max-context"], "Max context", type="int", group="model", min=1024, unit="tokens", help="Maximum context window in tokens."),
    _field(["models", 0, "kv"], "KV cache", group="model", suggestions=["int8", "fp16", "nvfp4", "k8v4", "k8v5"], help="KV cache format."),
    _field(["models", 0, "vision"], "Vision", group="model", suggestions=["dynamic"], help="Vision mode, e.g. dynamic."),
    _field(["models", 0, "spec"], "Speculative tokens", type="int", group="model", min=0, unit="tokens"),
    _field(["models", 0, "max-running"], "Max running", type="int", group="performance", min=1),
    _field(["models", 0, "fit-max-tokens"], "Fit max tokens", type="bool", group="performance"),
    _field(["models", 0, "temperature"], "Temperature", type="float", group="sampling", min=0, max=2),
    _field(["models", 0, "top-p"], "Top-p", type="float", group="sampling", min=0, max=1),
    _field(["models", 0, "top-k"], "Top-k", type="int", group="sampling", min=0),
    _field(["models", 0, "min-p"], "Min-p", type="float", group="sampling", min=0, max=1),
    _field(["models", 0, "presence-penalty"], "Presence penalty", type="float", group="sampling"),
    _field(["models", 0, "repetition-penalty"], "Repetition penalty", type="float", group="sampling", min=0),
    _field(["engine", "resident-experts"], "Resident experts", type="bool", group="engine"),
    _field(["engine", "resident-budget-gib"], "Resident budget", type="float", group="engine", min=0, unit="GiB"),
    _field(["engine", "expert-profile-save"], "Expert profile save", group="engine", help="Path for learned expert profile."),
    _field(["engine", "conversation-cache-mib"], "Conversation cache", type="int", group="engine", min=0, unit="MiB"),
    _field(["engine", "conversation-cache-disk-mib"], "Conversation disk cache", type="int", group="engine", min=0, unit="MiB"),
    _field(["server", "port"], "Server port", type="int", group="advanced", min=1, max=65535, help="Atlas expects port 8080."),
    _field(["server", "host"], "Server host", group="advanced", suggestions=["0.0.0.0"]),
    _field(["server", "allowed-host"], "Allowed host", group="advanced", suggestions=["*"]),
    _field(["server", "totals-file"], "Totals file", group="advanced", help="Optional metrics totals file path."),
]

LLAMA_FIELDS: list[dict[str, Any]] = [
    _field(["preset", "hf-repo"], "HF repo / quant", group="required", required_unless=["preset", "model"], help="Required unless Model path is set. Format: owner/repo:QUANT"),
    _field(["preset", "model"], "Model path", group="required", help="Alternative to HF repo: local GGUF path."),
    _field(["preset", "ctx-size"], "Context size", type="int", group="model", min=1024, unit="tokens"),
    _field(["preset", "parallel"], "Parallel slots", type="int", group="model", min=1),
    _field(["preset", "n-gpu-layers"], "GPU layers", group="model", suggestions=["all", "0", "99"], help="Use all or an integer layer count."),
    _field(["preset", "kv-unified"], "Unified KV cache", type="bool", group="model"),
    _field(["preset", "cache-type-k"], "Cache K", group="model", suggestions=["q8_0", "q4_0", "q5_0", "f16", "bf16"]),
    _field(["preset", "cache-type-v"], "Cache V", group="model", suggestions=["q8_0", "q4_0", "q5_0", "f16", "bf16"]),
    _field(["preset", "ubatch-size"], "ubatch size", type="int", group="performance", min=1),
    _field(["preset", "threads"], "Threads", type="int", group="performance", min=1, max=512),
    _field(["preset", "moe-cache-fit"], "MoE cache fit", type="bool", group="performance"),
    _field(["preset", "load-mode"], "Load mode", group="performance", suggestions=["none"]),
    _field(["preset", "mmproj-offload"], "mmproj offload", type="bool", group="performance"),
    _field(["preset", "jinja"], "Jinja", type="bool", group="performance"),
    _field(["preset", "cache-ram"], "Cache RAM", type="int", group="performance", min=0, unit="MiB"),
    _field(["preset", "cache-disk"], "Cache disk", group="performance", suggestions=["/var/cache/llama-cpp/prompts"], help="Prompt disk cache path (helper redirects to a writable dir)."),
    _field(["preset", "cache-disk-max-size"], "Cache disk max", type="int", group="performance", min=0, unit="MiB"),
    _field(["preset", "spec-type"], "Spec type", group="speculative", suggestions=["draft-mtp", "draft-dflash2"]),
    _field(["preset", "spec-draft-n-max"], "Spec draft n-max", type="int", group="speculative", min=0),
    _field(["preset", "spec-draft-hf"], "Spec draft HF repo", group="speculative", help="Optional draft model repo:QUANT."),
    _field(["preset", "spec-draft-sampling"], "Spec draft sampling", group="speculative", suggestions=["probabilistic", "greedy"]),
    _field(["preset", "image-min-tokens"], "Image min tokens", type="int", group="advanced", min=0, unit="tokens"),
    _field(["preset", "image-max-tokens"], "Image max tokens", type="int", group="advanced", min=0, unit="tokens"),
    _field(["preset", "chat-template-kwargs"], "Chat template kwargs", group="advanced", help='JSON string, e.g. {"current_date": ""}'),
]

DEFAULT_PAYLOADS: dict[str, dict[str, Any]] = {
    "basalt": {
        "version": 2,
        "models": [
            {
                "model": "",
                "alias": "local",
                "max-context": 262144,
                "kv": "int8",
                "vision": "dynamic",
                "spec": 8,
                "fit-max-tokens": True,
                "temperature": 1.0,
                "top-p": 0.95,
                "top-k": 20,
                "max-running": 1,
                "min-p": 0.0,
                "presence-penalty": 0.0,
                "repetition-penalty": 1.0,
            }
        ],
        "engine": {
            "resident-experts": True,
            "conversation-cache-disk-mib": 32768,
        },
        "server": {"port": 8080, "host": "0.0.0.0", "allowed-host": "*"},
    },
    "llama_cpp": {
        "preset": {
            "hf-repo": "",
            "ctx-size": 131072,
            "parallel": 2,
            "kv-unified": True,
            "n-gpu-layers": "all",
            "cache-type-k": "q8_0",
            "cache-type-v": "q4_0",
            "mmproj-offload": False,
            "threads": 8,
            "jinja": True,
        }
    },
}

ENGINE_FIELDS: dict[str, list[dict[str, Any]]] = {
    "basalt": BASALT_FIELDS,
    "llama_cpp": LLAMA_FIELDS,
}

GROUP_ORDER = ["required", "model", "performance", "engine", "sampling", "speculative", "advanced"]


def default_payload(engine: str) -> dict[str, Any]:
    import copy

    return copy.deepcopy(DEFAULT_PAYLOADS.get(engine, {}))


def default_model(engine: str) -> dict[str, Any]:
    return {
        "family": "",
        "format": "basalt" if engine == "basalt" else "gguf",
        "quant": "",
        "source_url": "",
        "source_revision": "",
        "file_path": "",
        "file_hash": "",
        "file_size_bytes": None,
        "params_total_b": None,
        "params_active_b": None,
        "bpw": None,
        "notes": "",
    }


def schema_for_engine(engine: str) -> dict[str, Any]:
    fields = ENGINE_FIELDS.get(engine)
    if fields is None:
        raise KeyError(engine)
    return {
        "engine": engine,
        "groups": [g for g in GROUP_ORDER if any(f["group"] == g for f in fields)],
        "fields": fields,
        "default_payload": default_payload(engine),
        "default_model": default_model(engine),
        "reasoning_effort": "max",
    }


def _get_path(data: Any, path: list[str | int]) -> Any:
    current = data
    for key in path:
        if isinstance(key, int):
            if not isinstance(current, list) or key >= len(current):
                return None
            current = current[key]
        else:
            if not isinstance(current, dict) or key not in current:
                return None
            current = current[key]
    return current


def _path_str(path: list[str | int]) -> str:
    return ".".join(str(p) for p in path)


def validate_recipe(engine: str, payload: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    issues: list[dict[str, Any]] = []

    def add(level: str, path: str, message: str) -> None:
        issues.append({"path": path, "level": level, "message": message})
        if level == "error":
            errors.append(message)
        else:
            warnings.append(message)

    if engine not in ENGINE_FIELDS:
        add("error", "engine", "engine must be basalt or llama_cpp")
        return {"valid": False, "errors": errors, "warnings": warnings, "issues": issues, "derived": {"max_context": None}}
    if not isinstance(payload, dict) or not payload:
        add("error", "payload", "payload must be a non-empty JSON object")
        return {"valid": False, "errors": errors, "warnings": warnings, "issues": issues, "derived": {"max_context": None}}

    fields = ENGINE_FIELDS[engine]
    field_payload = payload
    if engine == "llama_cpp" and not isinstance(payload.get("preset"), dict):
        field_payload = {"preset": payload}
    for field in fields:
        path = field["path"]
        value = _get_path(field_payload, path)
        pstr = _path_str(path)
        required = field.get("required", False)
        if field.get("required_unless") is not None:
            alt = _get_path(payload, field["required_unless"])
            required = not alt
        if required and (value is None or value == ""):
            add("error", pstr, f"{field['label']} is required")
            continue
        if value is None or value == "":
            continue
        ftype = field["type"]
        if ftype == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                add("error", pstr, f"{field['label']} must be an integer")
                continue
            if "min" in field and value < field["min"]:
                add("error", pstr, f"{field['label']} must be >= {field['min']}")
            if "max" in field and value > field["max"]:
                add("error", pstr, f"{field['label']} must be <= {field['max']}")
        elif ftype == "float":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                add("error", pstr, f"{field['label']} must be a number")
                continue
            if "min" in field and value < field["min"]:
                add("error", pstr, f"{field['label']} must be >= {field['min']}")
            if "max" in field and value > field["max"]:
                add("error", pstr, f"{field['label']} must be <= {field['max']}")
        elif ftype == "bool":
            if not isinstance(value, bool):
                add("error", pstr, f"{field['label']} must be true or false")
        elif ftype == "enum":
            if value not in (field.get("options") or []):
                add("error", pstr, f"{field['label']} must be one of: {', '.join(field.get('options') or [])}")
        elif ftype == "string":
            if not isinstance(value, str):
                add("error", pstr, f"{field['label']} must be text")

    if engine == "basalt":
        models = payload.get("models")
        if not isinstance(models, list) or not models:
            add("error", "models", "basalt payload requires a non-empty models array")
        elif not isinstance(models[0], dict):
            add("error", "models.0", "models[0] must be an object")
        if _get_path(payload, ["models", 0, "max-context"]) is None:
            add("warning", "models.0.max-context", "models[0].max-context is not set")
        if _get_path(payload, ["models", 0, "alias"]) is None:
            add("warning", "models.0.alias", "models[0].alias is missing (use 'local')")
        server = payload.get("server")
        if isinstance(server, dict) and server.get("port") not in (None, 8080):
            add("warning", "server.port", "server.port should be 8080; the app expects the model on port 8080")
    elif engine == "llama_cpp":
        preset_payload = payload.get("preset") if isinstance(payload.get("preset"), dict) else payload
        if not isinstance(preset_payload, dict) or not preset_payload:
            add("error", "preset", "llama.cpp payload requires a preset object")
        if not preset_payload.get("hf-repo") and not preset_payload.get("model"):
            add("error", "preset.hf-repo", "hf-repo (or model) is required")
        if "ctx-size" not in preset_payload:
            add("warning", "preset.ctx-size", "preset.ctx-size is not set")

    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "issues": issues,
        "derived": {"max_context": extract_max_context(engine, payload)},
    }
