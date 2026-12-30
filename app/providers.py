from __future__ import annotations

import re
from pathlib import Path
from typing import Any

PROVIDER_STATIC_DIR = Path(__file__).resolve().parent / "static" / "providers"

# Logos are fetched from Simple Icons on the public internet at development
# time and committed locally; runtime serves them from this app only.
PROVIDERS: list[dict[str, Any]] = [
    {
        "id": "qwen",
        "name": "Qwen",
        "color": "#082DFF",
        "aliases": ["qwen", "qwen2", "qwen3", "qwen4", "qwq"],
        "logo": "qwen.svg",
    },
    {
        "id": "meta",
        "name": "Meta",
        "color": "#0467DF",
        "aliases": ["meta", "llama", "muse", "glimmer", "codellama"],
        "logo": "meta.svg",
    },
    {
        "id": "nvidia",
        "name": "NVIDIA",
        "color": "#76B900",
        "aliases": ["nvidia", "nemotron", "nemochonk"],
        "logo": "nvidia.svg",
    },
    {
        "id": "google",
        "name": "Google",
        "color": "#4285F4",
        "aliases": ["google", "gemma", "gemini", "palm"],
        "logo": "google.svg",
    },
    {
        "id": "mistral",
        "name": "Mistral AI",
        "color": "#FA520F",
        "aliases": ["mistral", "mixtral", "codestral", "magistral", "devstral"],
        "logo": "mistralai.svg",
    },
    {
        "id": "deepseek",
        "name": "DeepSeek",
        "color": "#5786FE",
        "aliases": ["deepseek"],
        "logo": "deepseek.svg",
    },
    {
        "id": "anthropic",
        "name": "Anthropic",
        "color": "#D97757",
        "aliases": ["anthropic", "claude"],
        "logo": "anthropic.svg",
    },
]


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", text.lower()) if t]


def provider_public(provider: dict[str, Any]) -> dict[str, Any]:
    logo = provider.get("logo")
    return {
        "id": provider["id"],
        "name": provider["name"],
        "color": provider["color"],
        "aliases": list(provider.get("aliases") or []),
        "logo_url": f"/api/v1/model-providers/{provider['id']}/logo.svg" if logo else None,
    }


def list_providers() -> list[dict[str, Any]]:
    return [provider_public(p) for p in PROVIDERS]


def resolve_provider(*texts: str | None) -> dict[str, Any] | None:
    combined = " ".join(t for t in texts if t).lower()
    if not combined.strip():
        return None
    tokens = _tokens(combined)
    for provider in PROVIDERS:
        for alias in provider.get("aliases") or []:
            a = alias.lower()
            if len(a) <= 2:
                if any(tok == a for tok in tokens):
                    return provider
            else:
                if any(tok == a or tok.startswith(a) for tok in tokens):
                    return provider
    return None


def provider_logo_path(provider_id: str) -> Path | None:
    for provider in PROVIDERS:
        if provider["id"] == provider_id and provider.get("logo"):
            path = PROVIDER_STATIC_DIR / provider["logo"]
            if path.is_file():
                return path
    return None
