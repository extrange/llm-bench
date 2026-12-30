from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Iterable, Sequence


def _invert(matrix: list[list[float]]) -> list[list[float]]:
    n = len(matrix)
    aug = [row[:] + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if abs(aug[pivot][col]) < 1e-12:
            continue
        aug[col], aug[pivot] = aug[pivot], aug[col]
        div = aug[col][col]
        aug[col] = [v / div for v in aug[col]]
        for r in range(n):
            if r == col:
                continue
            factor = aug[r][col]
            if factor == 0:
                continue
            aug[r] = [a - factor * b for a, b in zip(aug[r], aug[col])]
    return [row[n:] for row in aug]


def fit_bradley_terry(
    matches: Sequence[tuple[Any, Any, float]],
    *,
    scale: float = 400.0 / math.log(10.0),
    center: float = 1500.0,
    prior: float = 0.5,
    iterations: int = 500,
) -> list[dict[str, Any]]:
    """Fit Bradley-Terry ratings with approximate standard errors.

    Each match is (player_a, player_b, score_a) where score_a is 1.0 for an A
    win, 0.0 for a B win, and 0.5 for a tie. Ties split weight equally.
    Players without any games are omitted.
    """
    players = sorted({p for a, b, _ in matches for p in (a, b)})
    if not players:
        return []
    index = {p: i for i, p in enumerate(players)}
    n_games: dict[tuple[int, int], float] = defaultdict(float)
    wins = [0.0] * len(players)
    played_games = [0.0] * len(players)
    for a, b, score_a in matches:
        if a == b:
            continue
        i, j = index[a], index[b]
        if i > j:
            i, j, score_a = j, i, 1.0 - score_a
        n_games[(i, j)] += 1.0
        n_games[(j, i)] += 1.0
        wins[index[a]] += float(score_a)
        wins[index[b]] += 1.0 - float(score_a)
        played_games[index[a]] += 1.0
        played_games[index[b]] += 1.0

    active = [i for i in range(len(players)) if played_games[i] > 0]
    if not active:
        return []
    p = [1.0] * len(players)
    for _ in range(iterations):
        new = p[:]
        max_change = 0.0
        for i in active:
            denom = prior
            for j in active:
                if i == j:
                    continue
                nij = n_games.get((i, j), 0.0)
                if nij:
                    denom += nij / (p[i] + p[j])
            val = (wins[i] + prior * 0.5) / denom
            max_change = max(max_change, abs(val - p[i]))
            new[i] = max(val, 1e-9)
        # keep geometric mean at 1 for identifiability
        log_mean = sum(math.log(new[i]) for i in active) / len(active)
        norm = math.exp(log_mean)
        for i in active:
            new[i] /= norm
        p = new
        if max_change < 1e-10:
            break

    # Fisher information for log-strengths with prior precision
    m = len(active)
    pos = {player_idx: k for k, player_idx in enumerate(active)}
    info = [[0.0] * m for _ in range(m)]
    for i in active:
        pi = p[i]
        for j in active:
            if i >= j:
                continue
            nij = n_games.get((i, j), 0.0)
            if not nij:
                continue
            info_val = nij * pi * p[j] / ((pi + p[j]) ** 2)
            ii, jj = pos[i], pos[j]
            info[ii][ii] += info_val
            info[jj][jj] += info_val
            info[ii][jj] -= info_val
            info[jj][ii] -= info_val
    for k in range(m):
        info[k][k] += prior
    cov = _invert(info)

    result = []
    for i in active:
        k = pos[i]
        variance = max(cov[k][k], 0.0)
        result.append(
            {
                "player": players[i],
                "rating": center + scale * math.log(p[i]),
                "se": scale * math.sqrt(variance),
                "matches": int(played_games[i]),
                "wins": wins[i],
            }
        )
    result.sort(key=lambda r: r["rating"], reverse=True)
    return result


def outcome_to_score(outcome: str, left_id: int, right_id: int) -> tuple[int, int, float] | None:
    if outcome == "left":
        return left_id, right_id, 1.0
    if outcome == "right":
        return left_id, right_id, 0.0
    if outcome == "tie":
        return left_id, right_id, 0.5
    return None  # both_bad is stored but excluded from Elo


def ratings_from_rows(rows: Iterable[Any]) -> list[dict[str, Any]]:
    """rows provide left_recipe_id, right_recipe_id, outcome."""
    matches = []
    for row in rows:
        mapped = outcome_to_score(row.outcome, row.left_recipe_id, row.right_recipe_id)
        if mapped:
            matches.append(mapped)
    return fit_bradley_terry(matches)


def pareto_frontier(items: Sequence[dict[str, Any]], x_key: str = "x", y_key: str = "y") -> set[Any]:
    """Return ids that are not dominated (minimise x, maximise y)."""
    valid_ids = set()
    for item in items:
        x, y = item.get(x_key), item.get(y_key)
        if x is None or y is None:
            continue
        dominated = False
        for other in items:
            ox, oy = other.get(x_key), other.get(y_key)
            if ox is None or oy is None:
                continue
            if (ox <= x and oy >= y) and (ox < x or oy > y):
                dominated = True
                break
        if not dominated:
            valid_ids.add(item.get("id"))
    return valid_ids
