import math

from app.ranking import fit_bradley_terry, outcome_to_score, pareto_frontier


def test_bt_orders_stronger_player_higher():
    matches = (
        [(1, 2, 1.0)] * 6
        + [(2, 3, 1.0)] * 6
        + [(1, 3, 1.0)] * 4
        + [(1, 3, 0.0)]
    )
    ratings = {r["player"]: r for r in fit_bradley_terry(matches)}
    assert ratings[1]["rating"] > ratings[2]["rating"] > ratings[3]["rating"]
    assert ratings[1]["se"] > 0


def test_bt_ties_split_and_unknown_player_omitted():
    ratings = fit_bradley_terry([(1, 2, 0.5)] * 4)
    assert len(ratings) == 2
    assert abs(ratings[0]["rating"] - ratings[1]["rating"]) < 1e-6
    assert all(abs(r["rating"] - 1500) < 1e-6 for r in ratings)


def test_outcome_mapping():
    assert outcome_to_score("left", 3, 4) == (3, 4, 1.0)
    assert outcome_to_score("right", 3, 4) == (3, 4, 0.0)
    assert outcome_to_score("tie", 3, 4) == (3, 4, 0.5)
    assert outcome_to_score("both_bad", 3, 4) is None


def test_pareto_frontier():
    items = [
        {"id": 1, "x": 100, "y": 10},
        {"id": 2, "x": 120, "y": 12},
        {"id": 3, "x": 130, "y": 10},
        {"id": 4, "x": 90, "y": 9},
        {"id": 5, "x": None, "y": 99},
    ]
    assert pareto_frontier(items) == {1, 2, 4}
