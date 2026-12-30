from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import httpx

from .providers import provider_public, resolve_provider
from .recipe_schema import default_model, default_payload

HF_HOSTS = {"huggingface.co", "www.huggingface.co", "hf.co"}
QUANT_TOKEN_RE = re.compile(
    r"(?i)(?<![A-Za-z0-9])(UD-)?("
    r"IQ\d+(?:_[A-Z0-9]+)+"
    r"|Q\d+_K_[SML]"
    r"|Q\d+_K"
    r"|Q\d+_\d+"
    r"|Q\d+"
    r"|BF16|F16|F32|MXFP4(?:_MOE)?|MXFP8|NVFP4|FP8"
    r")(?![A-Za-z0-9])"
)
QUANT_FULL_RE = re.compile(
    r"(?i)^(UD-)?((?:IQ\d+(?:_[A-Z0-9]+)+)|(?:Q\d+_K_[SML])|(?:Q\d+_K)|(?:Q\d+_\d+)|(?:Q\d+)|(?:BF16)|(?:F16)|(?:F32)|(?:MXFP4(?:_MOE)?)|(?:MXFP8)|(?:NVFP4)|(?:FP8))$"
)
SHARD_RE = re.compile(r"-\d{5}-of-\d{5}$", re.I)
STOP_FAMILY_TOKENS = {
    "gguf", "basalt", "awq", "gptq", "fp8", "fp16", "bf16", "f16", "f32",
    "uncensored", "abliterated", "preview", "experimental", "imatrix", "moe",
    "instruct", "it", "ud",
}
QUANT_PREFERENCE = [
    "UD-IQ4_XS", "IQ4_XS", "Q4_K_M", "Q4_K_S", "Q5_K_M", "Q5_K_S",
    "Q6_K", "Q8_0", "BF16", "F16", "F32",
]


class HFInspectError(ValueError):
    pass


def _fetch_json(url: str, token: str = "") -> Any:
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with httpx.Client(timeout=20.0, follow_redirects=True) as client:
        response = client.get(url, headers=headers)
    if response.status_code == 404:
        raise HFInspectError("Hugging Face repository or file not found")
    if response.status_code in {401, 403}:
        raise HFInspectError("Hugging Face repository requires authentication (set HF_TOKEN)")
    if response.status_code >= 400:
        raise HFInspectError(f"Hugging Face API returned HTTP {response.status_code}")
    return response.json()


def parse_hf_url(raw: str) -> tuple[str, str | None, str | None, str]:
    text = raw.strip()
    if not text:
        raise HFInspectError("Enter a Hugging Face repository URL or owner/repo")
    quant_hint: str | None = None
    selected_path: str | None = None
    revision: str = "main"
    if "://" not in text:
        bare = text.strip("/")
        if ":" in bare:
            bare, quant_hint = bare.rsplit(":", 1)
        parts = bare.split("/")
        if len(parts) != 2:
            raise HFInspectError("Use a Hugging Face URL or owner/repo")
        repo_id = "/".join(parts)
    else:
        parsed = urlparse(text)
        host = (parsed.hostname or "").lower()
        if host not in HF_HOSTS:
            raise HFInspectError("Only huggingface.co repository URLs are supported")
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) < 2:
            raise HFInspectError("URL must point to a Hugging Face model repository")
        repo_id = f"{parts[0]}/{parts[1]}"
        if repo_id.endswith(".git"):
            repo_id = repo_id[:-4]
        rest = parts[2:]
        if rest and rest[0] in {"blob", "resolve", "tree"}:
            revision = rest[1] if len(rest) > 1 else "main"
            selected_path = "/".join(rest[2:]) if len(rest) > 2 else None
    repo_id = repo_id.strip("/")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo_id):
        raise HFInspectError("Invalid Hugging Face repository id")
    return repo_id, quant_hint, selected_path, revision


def _quant_from_name(name: str) -> str | None:
    stem = SHARD_RE.sub("", Path(name).stem)
    matches = list(QUANT_TOKEN_RE.finditer(stem))
    if not matches:
        return None
    match = matches[-1]
    prefix = match.group(1) or ""
    return f"{prefix.upper()}{match.group(2).upper()}"


def _clean_family_token(token: str) -> bool:
    if not token:
        return True
    lower = token.lower()
    if lower in STOP_FAMILY_TOKENS:
        return True
    return bool(QUANT_FULL_RE.fullmatch(token)) or bool(QUANT_FULL_RE.fullmatch(f"UD-{token}"))


def _derive_family(repo_name: str, info: dict[str, Any]) -> tuple[str, str | None]:
    base_model = None
    card = info.get("cardData") if isinstance(info.get("cardData"), dict) else {}
    raw_base = card.get("base_model") or card.get("baseModel")
    if isinstance(raw_base, list):
        for item in raw_base:
            if isinstance(item, str):
                base_model = item
                break
            if isinstance(item, dict) and isinstance(item.get("id"), str):
                base_model = item["id"]
                break
    elif isinstance(raw_base, str):
        base_model = raw_base
    if base_model is None:
        for tag in info.get("tags") or []:
            if isinstance(tag, str) and tag.startswith("base_model:"):
                base_model = tag.split("base_model:", 1)[1]
                break
    source_name = base_model.split("/")[-1] if base_model else repo_name
    tokens = re.split(r"[-_\s]+", source_name)
    cleaned: list[str] = []
    for token in tokens:
        if _clean_family_token(token):
            continue
        cleaned.append(token)
    family = "-".join(cleaned).strip("-") or source_name
    return family, base_model


def _parse_params(*texts: str) -> tuple[float | None, float | None]:
    combined = " ".join(t for t in texts if t)
    active = None
    active_match = re.search(r"(?<![A-Za-z0-9])A(\d+(?:\.\d+)?)B(?![A-Za-z0-9])", combined, re.I)
    if active_match:
        active = float(active_match.group(1))
    total = None
    for match in re.finditer(r"(?<![A-Za-z0-9])(\d+(?:\.\d+)?)B(?![A-Za-z0-9])", combined):
        start = match.start(1)
        if start > 0 and combined[start - 1].upper() == "A":
            continue
        total = float(match.group(1))
        break
    if total is None and active is not None:
        total = active
    return total, active


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:72].rstrip("-") or "recipe"


def _detect_context(repo_id: str, token: str, warnings: list[str]) -> int | None:
    try:
        config = _fetch_json(f"https://huggingface.co/{quote(repo_id, safe='/')}/resolve/main/config.json", token)
    except Exception:
        return None
    if not isinstance(config, dict):
        return None
    candidates = [config.get("max_position_embeddings")]
    text_config = config.get("text_config")
    if isinstance(text_config, dict):
        candidates.append(text_config.get("max_position_embeddings"))
    for value in candidates:
        if isinstance(value, (int, float)) and value >= 1024:
            return int(value)
    return None


def inspect_hf_repo(raw_url: str, token: str = "") -> dict[str, Any]:
    repo_id, quant_hint, selected_path, url_revision = parse_hf_url(raw_url)
    encoded_repo = quote(repo_id, safe="/")
    info = _fetch_json(f"https://huggingface.co/api/models/{encoded_repo}", token)
    if not isinstance(info, dict):
        raise HFInspectError("Unexpected Hugging Face API response")
    files: list[dict[str, Any]] = []
    try:
        tree = _fetch_json(f"https://huggingface.co/api/models/{encoded_repo}/tree/main?recursive=true", token)
    except Exception:
        tree = None
    if isinstance(tree, list):
        for entry in tree:
            if not isinstance(entry, dict) or entry.get("type") not in (None, "file"):
                continue
            path = entry.get("path")
            if not isinstance(path, str):
                continue
            size = entry.get("size")
            lfs = entry.get("lfs")
            if isinstance(lfs, dict) and isinstance(lfs.get("size"), (int, float)):
                size = lfs["size"]
            files.append({"path": path, "size": int(size) if isinstance(size, (int, float)) else None})
    if not files:
        for sibling in info.get("siblings") or []:
            if isinstance(sibling, dict) and isinstance(sibling.get("rfilename"), str):
                files.append({"path": sibling["rfilename"], "size": None})

    gguf_files = [
        f for f in files
        if f["path"].lower().endswith(".gguf")
        and not Path(f["path"]).name.lower().startswith("mmproj")
        and ".imatrix." not in Path(f["path"]).name.lower()
    ]
    basalt_files = [f for f in files if f["path"].lower().endswith(".basalt")]

    engine_options: list[str] = []
    if gguf_files:
        engine_options.append("llama_cpp")
    if basalt_files:
        engine_options.append("basalt")
    if not engine_options:
        raise HFInspectError("No .gguf or .basalt files found in this repository")
    if len(engine_options) == 1:
        engine = engine_options[0]
    else:
        engine = "basalt" if "basalt" in raw_url.lower() or "basalt" in repo_id.lower() else "llama_cpp"

    warnings: list[str] = []
    repo_name = repo_id.split("/")[-1]
    family, base_model = _derive_family(repo_name, info)
    provider = resolve_provider(family, repo_name, base_model or "")
    if provider is None:
        warnings.append("No known manufacturer matched this family; the card will use a monogram fallback.")
    if len(engine_options) > 1:
        warnings.append("Repository contains both .gguf and .basalt files; detected engine can be changed manually.")
    if info.get("gated") and info.get("gated") is not False:
        warnings.append("This Hugging Face repository is gated; access may require an HF token or acceptance.")

    context_size = _detect_context(repo_id, token, warnings)
    if context_size is None:
        warnings.append("Context length was not detected from repository metadata; using a sensible default.")
    else:
        warnings.append(f"Context length {context_size} detected from config.json.")

    quant_options: list[dict[str, Any]] = []
    if engine == "llama_cpp":
        grouped: dict[str, dict[str, Any]] = {}
        for item in gguf_files:
            path = item["path"]
            quant = _quant_from_name(path)
            key = (quant or Path(path).stem).upper()
            entry = grouped.setdefault(
                key,
                {"quant": quant or "", "label": quant or Path(path).name, "files": [], "size_bytes": 0, "has_size": False},
            )
            entry["files"].append(path)
            if item["size"] is not None:
                entry["size_bytes"] += int(item["size"])
                entry["has_size"] = True
        options = list(grouped.values())
        for option in options:
            option["hf_repo"] = f"{repo_id}:{option['quant']}" if option["quant"] else repo_id
            option["size_bytes"] = option["size_bytes"] if option["has_size"] else None
            option.pop("has_size", None)
            option["id"] = option["quant"] or option["label"]
        preferred_index = {q.upper(): idx for idx, q in enumerate(QUANT_PREFERENCE)}
        options.sort(key=lambda o: (preferred_index.get(o["label"].upper(), len(preferred_index)), -(o["size_bytes"] or 0), o["label"].lower()))
        if any(not o["quant"] for o in options):
            warnings.append("Some GGUF files did not have a recognizable quant suffix; check the generated hf-repo value.")

        def matches_selected(option: dict[str, Any]) -> bool:
            if selected_path and selected_path in option["files"]:
                return True
            if quant_hint and option["quant"].upper() == quant_hint.upper():
                return True
            return False

        selected = next((o for o in options if matches_selected(o)), None)
        if selected is None:
            # If repo name mentions a quant, try that too.
            name_quant = _quant_from_name(repo_name)
            if name_quant:
                selected = next((o for o in options if o["quant"].upper() == name_quant.upper()), None)
        if selected is None and options:
            selected = options[0]
        if selected is None:
            raise HFInspectError("No usable .gguf model files found")
        quant_options = options
    else:
        candidates = []
        for item in basalt_files:
            path = item["path"]
            basename = Path(path).name
            quant = _quant_from_name(basename) or _quant_from_name(repo_name) or ""
            model_path = f"/var/lib/basalt/models/{basename}"
            candidates.append(
                {
                    "id": path,
                    "quant": quant,
                    "label": basename,
                    "files": [path],
                    "size_bytes": item["size"],
                    "model_path": model_path,
                }
            )
        candidates.sort(key=lambda o: (o["size_bytes"] is None, o["size_bytes"] or 0, o["label"].lower()))
        selected = None
        if selected_path:
            selected = next((o for o in candidates if o["files"][0] == selected_path), None)
        if selected is None and quant_hint:
            selected = next((o for o in candidates if o["quant"].upper() == quant_hint.upper()), None)
        if selected is None:
            selected = candidates[0]
        quant_options = candidates
        warnings.append("Basalt pack must exist on atlas at the predicted local path before running; recipe creation does not download weights.")

    model = default_model(engine)
    payload = default_payload(engine)
    model.update(
        {
            "family": family,
            "format": "gguf" if engine == "llama_cpp" else "basalt",
            "quant": selected.get("quant", ""),
            "source_url": f"https://huggingface.co/{repo_id}",
            "source_revision": info.get("sha") if isinstance(info.get("sha"), str) else url_revision,
            "file_size_bytes": selected.get("size_bytes"),
            "params_total_b": _parse_params(family, repo_name)[0],
            "params_active_b": _parse_params(family, repo_name)[1],
        }
    )
    if engine == "llama_cpp":
        payload.setdefault("preset", {})["hf-repo"] = selected["hf_repo"]
        if context_size:
            payload["preset"]["ctx-size"] = context_size
    else:
        model["file_path"] = selected["model_path"]
        payload.setdefault("models", [{}])[0]["model"] = selected["model_path"]
        if context_size:
            payload["models"][0]["max-context"] = context_size
    if selected.get("size_bytes") is None:
        warnings.append("Selected file size was not available from the Hugging Face API.")

    recipe_name = _slug(f"{family}-{selected.get('quant') or ''}")
    return {
        "repo_id": repo_id,
        "source_url": model["source_url"],
        "source_revision": model["source_revision"],
        "engine": engine,
        "engine_options": engine_options,
        "engine_labels": {"basalt": "Basalt", "llama_cpp": "llama.cpp"},
        "model": model,
        "payload": payload,
        "recipe_name": recipe_name,
        "quant_options": quant_options,
        "selected_quant_id": selected["id"],
        "provider": provider_public(provider) if provider else None,
        "warnings": warnings,
        "context_size": context_size,
    }
