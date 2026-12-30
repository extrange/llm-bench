from __future__ import annotations

import hashlib
import html
from pathlib import Path
from typing import Any

from .base import TrialResult


def run_simulated_trial(
    *,
    task_slug: str,
    task_prompt: str,
    recipe_name: str,
    attempt_index: int,
    target_dir: Path,
    objective: bool = False,
) -> TrialResult:
    """Create a deterministic placeholder static artifact for dev/demo runs."""
    target_dir.mkdir(parents=True, exist_ok=True)
    seed = hashlib.sha256(
        f"{task_slug}|{recipe_name}|{attempt_index}".encode()
    ).hexdigest()
    hue = int(seed[:4], 16) % 360
    layout = int(seed[4:6], 16) % 3
    if layout == 0:
        cards = "<div class='card'>Aurora</div><div class='card'>Basalt</div><div class='card'>Cinder</div>"
    elif layout == 1:
        cards = "<div class='card wide'>Northwind</div><div class='card'>Solstice</div>"
    else:
        cards = "<div class='card'>Tide</div><div class='card'>Moss</div><div class='card'>Ember</div>"
    title = html.escape(task_slug.replace("-", " ").title())
    body = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
:root{{--accent:hsl({hue} 45% 42%);--bg:hsl({hue} 25% 96%);}}
*{{box-sizing:border-box}}body{{margin:0;font-family:system-ui,sans-serif;background:var(--bg);color:#1c1917}}
header{{padding:3rem 6vw 2rem;background:linear-gradient(120deg,var(--accent),hsl({(hue+40)%360} 45% 30%));color:white}}
h1{{font-size:clamp(2rem,5vw,4rem);margin:0 0 .5rem}}main{{padding:2rem 6vw;display:grid;gap:1rem;grid-template-columns:repeat(auto-fit,minmax(200px,1fr))}}
.card{{background:white;border-radius:1rem;padding:2rem;box-shadow:0 8px 30px rgb(0 0 0 / .08);font-weight:600}}
.card.wide{{grid-column:span 2}}section{{padding:2rem 6vw}}footer{{padding:2rem 6vw;color:#57534e}}
</style></head>
<body><header><h1>{title}</h1><p>Task: {html.escape(task_prompt[:200])}</p></header>
<main>{cards}</main><section><h2>About</h2><p>Simulated artifact for local development. Attempt {attempt_index}.</p></section>
<footer>Static artifact</footer></body></html>
"""
    (target_dir / "index.html").write_text(body, encoding="utf-8")
    digest = hashlib.sha256(seed.encode()).digest()
    score = 1.0 if (objective and digest[0] % 2 == 0) else (0.0 if objective else None)
    return TrialResult(
        objective_score=score,
        objective_details={"simulated": True} if objective else {},
        tokens={"prompt_tokens": 1234, "completion_tokens": 256},
        metrics={"wall_s": 1.5, "prompt_tokens": 1234, "completion_tokens": 256},
        artifact_dir=target_dir,
        artifact_manifest={"simulated": True},
    )
