from app.runners.arc import build_prompt, parse_grid, score_grid


def test_parse_and_score():
    task = {
        "train": [{"input": [[1, 0], [0, 1]], "output": [[0, 1], [1, 0]]}],
        "test": [{"input": [[1, 1], [0, 1]], "output": [[0, 0], [1, 0]]}],
    }
    prompt = build_prompt(task, 0)
    assert "Test Input" in prompt
    parsed = parse_grid("...\n```json\n[[0,0],[1,0]]\n```\n")
    assert parsed == [[0, 0], [1, 0]]
    exact, shape, acc = score_grid(parsed, [[0, 0], [1, 0]])
    assert exact and shape and acc == 1.0
    exact, shape, acc = score_grid([[1, 0], [1, 0]], [[0, 0], [1, 0]])
    assert not exact and shape and acc == 0.75
    assert parse_grid("nonsense") is None
