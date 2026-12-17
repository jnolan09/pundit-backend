"""
Unit tests for app/library.py: the scoring rule, the Poisson model and the leaderboard
"""
from datetime import datetime, timedelta
from app import library
from app.library import MatchData, PredictionData, MODEL_NAME

START = datetime(2026, 9, 1, 15, 0)


def match(match_id, home, away, day, home_goals=None, away_goals=None):
    """A match `day` days after START; leave the goals out for an unplayed match."""
    return MatchData(match_id, home, away, START + timedelta(days=day), home_goals, away_goals)


# Scoring rule: 3 exact, 1 right result, 0 otherwise

def test_exact_score_gets_3_points():
    assert library.points(2, 1, 2, 1) == 3
    assert library.points(0, 0, 0, 0) == 3


def test_right_result_gets_1_point():
    assert library.points(1, 0, 3, 1) == 1  # home win
    assert library.points(1, 1, 2, 2) == 1  # draw
    assert library.points(0, 2, 1, 4) == 1  # away win


def test_wrong_result_gets_0_points():
    assert library.points(2, 0, 0, 1) == 0
    assert library.points(1, 1, 2, 0) == 0
    assert library.points(0, 3, 3, 3) == 0


# Poisson predictor

def test_poisson_probabilities_match_the_formula():
    # P(0 goals | 1.5) = e^-1.5 = 0.2231
    assert abs(library.poisson(0, 1.5) - 0.2231) < 0.0001
    # P(2 goals | 1.5) = 1.5^2 * e^-1.5 / 2! = 0.2510
    assert abs(library.poisson(2, 1.5) - 0.2510) < 0.0001


def test_probabilities_add_up_to_100():
    history = [match(1, 1, 2, 0, 3, 1), match(2, 2, 1, 7, 0, 0)]
    pick = library.predict(1, 2, history)
    assert abs(pick.home_win + pick.draw + pick.away_win - 100) < 0.5


def test_no_results_falls_back_to_league_averages():
    pick = library.predict(1, 2, [])
    assert pick.expected_home == library.DEFAULT_HOME_GOALS
    assert pick.expected_away == library.DEFAULT_AWAY_GOALS
    assert pick.home_win > pick.away_win  # home advantage


def test_new_team_counts_as_average():
    history = [match(1, 1, 2, 0, 2, 1), match(2, 2, 1, 7, 1, 2)]
    pick = library.predict(3, 4, history)  # teams 3 and 4 have never played
    assert pick.home_win > 0 and pick.away_win > 0


def test_stronger_team_is_favoured():
    # Team 1 beats everyone, team 3 loses to everyone
    history = [
        match(1, 1, 2, 0, 4, 0), match(2, 1, 3, 7, 5, 0), match(3, 2, 3, 14, 2, 0),
        match(4, 3, 1, 21, 0, 3), match(5, 2, 1, 28, 0, 2), match(6, 3, 2, 35, 1, 2),
    ]
    pick = library.predict(3, 1, history)
    assert pick.away_win > pick.home_win
    assert pick.expected_away > pick.expected_home
    assert pick.away_goals >= pick.home_goals


def test_most_likely_score_is_a_valid_score():
    pick = library.predict(1, 2, [match(1, 1, 2, 0, 9, 0)])
    assert 0 <= pick.home_goals <= library.MAX_GOALS
    assert 0 <= pick.away_goals <= library.MAX_GOALS


def test_unplayed_matches_are_ignored():
    played = [match(1, 1, 2, 0, 3, 0)]
    with_unplayed = played + [match(2, 2, 1, 7)]
    assert library.predict(1, 2, played) == library.predict(1, 2, with_unplayed)


# Model as a player

def test_model_only_uses_results_from_before_kick_off():
    # The Models pick for match 1 must not see match 1's own result
    matches = [match(1, 1, 2, 0, 7, 0), match(2, 1, 2, 7, 1, 1)]
    assert library.pick_for(matches[0], matches) == library.predict(1, 2, [])
    assert library.pick_for(matches[1], matches) == library.predict(1, 2, [matches[0]])


def test_leaderboard_includes_the_model_and_is_sorted():
    matches = [match(1, 1, 2, 0, 2, 1), match(2, 2, 1, 7, 0, 0), match(3, 1, 2, 14)]
    predictions = [
        PredictionData("alice", 1, 2, 1),  # exact: 3
        PredictionData("alice", 2, 1, 1),  # draw right: 1
        PredictionData("bob", 1, 0, 3),  # wrong: 0
        PredictionData("bob", 3, 2, 0),  # not played yet: no points
    ]
    rows = library.leaderboard(predictions, matches)
    names = [row.name for row in rows]
    assert MODEL_NAME in names
    assert names.index("alice") < names.index("bob")
    assert [row.points for row in rows] == sorted((row.points for row in rows), reverse=True)

    alice = next(row for row in rows if row.name == "alice")
    assert (alice.points, alice.exact, alice.played) == (4, 1, 2)
    bob = next(row for row in rows if row.name == "bob")
    assert (bob.points, bob.played) == (0, 1)


def test_model_only_scores_on_matches_people_predicted():
    # Match 1 has a result but nobody predicted it, so it only trains the Model
    matches = [match(1, 1, 2, 0, 1, 1), match(2, 2, 1, 7, 1, 1)]
    rows = library.leaderboard([PredictionData("carol", 2, 0, 0)], matches)
    model = next(row for row in rows if row.is_model)
    assert model.played == 1


def test_leaderboard_with_no_results_lists_the_model_on_zero():
    rows = library.leaderboard([], [match(1, 1, 2, 0)])
    assert len(rows) == 1
    assert rows[0].name == MODEL_NAME and rows[0].points == 0
