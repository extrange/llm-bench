from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlparse

import httpx
from fastmcp import FastMCP

DEEPSEEK_API_BASE = os.getenv("DEEPSEEK_API_BASE_URL", "https://api.deepseek.com").rstrip("/")
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "").strip()
TIMEOUT = float(os.getenv("DEEPSEEK_REQUEST_TIMEOUT", "30"))
MAX_FETCH_CHARS = int(os.getenv("DEEPSEEK_MAX_FETCH_CHARS", "30000"))

mcp = FastMCP("deepseek-search")


def _api_url(path: str) -> str:
    if DEEPSEEK_API_BASE.endswith("/v1"):
        return f"{DEEPSEEK_API_BASE}{path[3:]}"
    return f"{DEEPSEEK_API_BASE}{path}"


def _valid_url(value: Any) -> bool:
    if not isinstance(value, str) or len(value) > 8192:
        return False
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc) and not parsed.username and not parsed.password


async def _post(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    if not DEEPSEEK_API_KEY:
        raise RuntimeError("DEEPSEEK_API_KEY is not configured")
    headers = {"Authorization": f"Bearer {DEEPSEEK_API_KEY}"}
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        response = await client.post(_api_url(path), json=payload, headers=headers)
    response.raise_for_status()
    data = response.json()
    return data if isinstance(data, dict) else {}


@mcp.tool
async def search(query: str, count: int = 8) -> list[dict[str, str]]:
    """Search the live web. Returns titles, URLs, and model-oriented summaries."""
    q = query.strip()[:128]
    if not q:
        return []
    data = await _post(
        "/v1/tools/search",
        {"query": q, "count": max(1, min(int(count), 20)), "need_content": False},
    )
    results = data.get("results") or []
    out: list[dict[str, str]] = []
    for item in results:
        if not isinstance(item, dict) or not _valid_url(item.get("url")):
            continue
        out.append(
            {
                "title": str(item.get("title") or item["url"]),
                "url": str(item["url"]),
                "summary": str(item.get("summary") or item.get("snippet") or ""),
                "date": str(item.get("date") or ""),
            }
        )
    return out


@mcp.tool
async def fetch(url: str) -> dict[str, str]:
    """Fetch a web page URL and return its title and Markdown content."""
    if not _valid_url(url):
        raise ValueError("url must be an http(s) URL without credentials")
    data = await _post("/v1/tools/fetch", {"url": url})
    return {
        "url": url,
        "title": str(data.get("title") or ""),
        "content": str(data.get("content") or "")[:MAX_FETCH_CHARS],
    }


if __name__ == "__main__":
    host = os.getenv("MCP_HOST", "0.0.0.0")
    port = int(os.getenv("MCP_PORT", "8000"))
    mcp.run(transport="streamable-http", host=host, port=port)
