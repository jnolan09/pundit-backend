"""
The PundIt library: a Poisson model that predicts match scores, the scoring rule,
and "the Model" as a player on the leaderboard.

There's no database code in here. crud.py turns database rows into MatchData and
PredictionData first, so every function can be unit tested on its own (tests/test_library.py).

How the prediction works (based on Maher, 1982):
    attack  = team goals scored per game / league goals per team per game
    defence = team goals conceded per game / league goals per team per game
    expected home goals = home attack x away defence x league home goals per game
    expected away goals = away attack x home defence x league away goals per game
    P(k goals) = lambda^k * e^-lambda / k!
Home and away goals are treated as independent, so P(h-a) = P(h goals) x P(a goals).
"""
import math
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Iterable, List, Optional, Tuple

MODEL_NAME = "The Model"
MAX_GOALS = 10  # Scores up to 10-10 are summed, anything higher is negligible
DEFAULT_HOME_GOALS = 1.5  # League averages used before any match has finished
DEFAULT_AWAY_GOALS = 1.2
PRIOR_GAMES = 1  # Every team starts with one "average" game, so one result cant dominate
MIN_EXPECTED_GOALS = 0.1  # Expected goals are kept between these limits
MAX_EXPECTED_GOALS = 5.0


@dataclass(frozen=True)
class MatchData:
    id: int
    home_id: int
    away_id: int
    kickoff: datetime
    home_goals: Optional[int] = None  # None until the admin enters the result
    away_goals: Optional[int] = None

    @property
    def finished(self) -> bool:
        return self.home_goals is not None and self.away_goals is not None


@dataclass(frozen=True)
class PredictionData:
    user: str
    match_id: int
    home_goals: int
    away_goals: int


@dataclass(frozen=True)
class ModelPick:
    home_goals: int  # Most likely score
    away_goals: int
    home_win: float  # Percentages, adding up to about 100
    draw: float
    away_win: float
    excepted_home: float  # Expected goals (lambda) for each side
    expected_away: float


@dataclass
class Standing:
    name: str
    points: int = 0
    exact: int = 0  # 3 point predicitons
    right_result: int = 0  # 1 point predicitions
    played: int = 0  # Finished matches predicted
    is_model: bool = False


# Scoring rule
def outcome(home_goals: int, away_goals: int) -> int:
    # 1 for a home win, 0 for a draw, -1 for an away win
    return (home_goals > away_goals) - (home_goals < away_goals)


def points(pred_home: int, pred_away: int, real_home: int, real_away: int) -> int:
    # 3 points for the exact score, 1 for the right result, 0 otherwise
    if (pred_home, pred_away) == (real_home, real_away):
        return 3
    if outcome(pred_home, pred_away) == outcome(real_home, real_away):
        return 1
    return 0


# Poisson pedictor
def poisson(k: int, lam: float) -> float:
    # Probability of exactly k goals when lam goals are expected
    return lam ** k * math.exp(-lam) / math.factorial(k)


def _strength(team_id: int, played: List[MatchData], team_avg: float) -> Tuple[float, float]:
    # (attack, defence) relative to the league, 1.0 is average, and a team with no games is average
    games = [m for m in played if team_id in (m.home_id, m.away_id)]
    scored = sum(m.home_goals if m.home_id == team_id else m.away_goals for m in games)
    conceded = sum(m.away_goals if m.home_id == team_id else m.home_goals for m in games)
    count = len(games) + PRIOR_GAMES
    attack = (scored + PRIOR_GAMES * team_avg) / count / team_avg
    defence = (conceded + PRIOR_GAMES * team_avg) / count / team_avg
    return attack, defence


def _clamp(goals: float) -> float:
    return min(MAX_EXPECTED_GOALS, max(MIN_EXPECTED_GOALS, goals))


def expected_goals(home_id: int, away_id: int, history: Iterable[MatchData]) -> Tuple[float, float]:
    # Expected goals for each side, from finished matches only
    played = [m for m in history if m.finished]
    if not played:
        return DEFAULT_HOME_GOALS, DEFAULT_AWAY_GOALS
    home_avg = sum(m.home_goals for m in played) / len(played)
    away_avg = sum(m.away_goals for m in played) / len(played)
    team_avg = (home_avg + away_avg) / 2
    if team_avg == 0:  # Every game so far ended 0-0
        return MIN_EXPECTED_GOALS, MIN_EXPECTED_GOALS
    home_attack, home_defence = _strength(home_id, played, team_avg)
    away_attack, away_defence = _strength(away_id, played, team_avg)
    return (_clamp(home_attack * away_defence * home_avg),
            _clamp(away_attack * home_defence * away_avg))


def predict(home_id: int, away_id: int, history: Iterable[MatchData]) -> ModelPick:
    # The most likely score and home/draw/away percentages for one fixture
    exp_home, exp_away = expected_goals(home_id, away_id, history)
    home_probs = [poisson(k, exp_home) for k in range(MAX_GOALS + 1)]
    away_probs = [poisson(k, exp_away) for k in range(MAX_GOALS + 1)]
    home_win = draw = away_win = 0.0
    best_score, best_p = (0, 0), -1.0
    for h, p_home in enumerate(home_probs):
        for a, p_away in enumerate(away_probs):
            p = p_home * p_away
            if h > a:
                home_win += p
            elif h == a:
                draw += p
            else:
                away_win += p
            if p > best_p:
                best_score, best_p = (h, a), p

    total = home_win + draw + away_win  # Just under 1, because scores above MAX_GOALS are left out
    return ModelPick(
        home_goals=best_score[0],
        away_goals=best_score[1],
        home_win=round(100 * home_win / total, 1),
        draw=round(100 * draw / total, 1),
        away_win=round(100 * away_win / total, 1),
        excepted_home=round(exp_home, 2),
        expected_away=round(exp_away, 2),
    )


# The model as a player
def pick_for(match: MatchData, matches: Iterable[MatchData]) -> ModelPick:
    # The models pick for one match, using only results from before kick off
    history = [m for m in matches if m.finished and m.kickoff < match.kickoff]
    return predict(match.home_id, match.away_id, history)


def _record(row: Standing, pts: int) -> None:
    row.played += 1
    row.points += pts
    if pts == 3:
        row.exact += 1
    elif pts == 1:
        row.right_result += 1


def leaderbaord(predictions: Iterable[PredictionData], matches: List[MatchData]) -> List[Standing]:
    """
    Every user plus the Model, sorted by points, then exact scores, then name.

    The Model only scores on matches that at least one person predicted,
    so its a fair comparison with the humans. It still learns team from every past result,
    it doesnt earn points for matches nobody predicted.
    """
    finished = {m.id: m for m in matches if m.finished}
    table: Dict[str, Standing] = {}
    contested = set()

    for p in predictions:
        row = table.setdefault(p.user, Standing(p.user))
        m = finished.get(p.match_id)
        if m:
            _record(row, points(p.home_goals, p.away_goals, m.home_goals, m.away_goals))
            contested.add(m.id)

    model = Standing(MODEL_NAME, is_model=True)
    for match_id in sorted(contested):
        m = finished[match_id]
        pick = pick_for(m, matches)
        _record(model, points(pick.home_goals, pick.away_goals, m.home_goals, m.away_goals))
    table[MODEL_NAME] = model
    return sorted(table.values(), key=lambda r: (-r.points, -r.exact, r.name.lower()))
