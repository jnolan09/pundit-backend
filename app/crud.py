"""
All the database queries live here, so main.py only has to deal with HTTP
(requests, responses and status codes). The Repository pattern.
"""
from typing import List, Optional
from sqlalchemy import case, func
from sqlalchemy.orm import Session
from . import library, models, schemas


# Teams
def get_teams(db: Session) -> List[models.Team]:
    return db.query(models.Team).order_by(models.Team.name).all()


def get_team(db: Session, team_id: int) -> Optional[models.Team]:
    return db.get(models.Team, team_id)


# Matches
def get_matches(db: Session, gameweek: Optional[int] = None, finished: Optional[bool] = None) -> List[models.Match]:
    # All matches, filtered by gameweek and by whether they have a result
    query = db.query(models.Match)
    if gameweek is not None:
        query = query.filter(models.Match.gameweek == gameweek)
    if finished is True:
        query = query.filter(models.Match.status == models.FINISHED)
    elif finished is False:
        query = query.filter(models.Match.status != models.FINISHED)
    return query.order_by(models.Match.kickoff, models.Match.id).all()


def get_match(db: Session, match_id: int) -> Optional[models.Match]:
    return db.get(models.Match, match_id)


def create_match(db: Session, match: schemas.MatchCreate) -> models.Match:
    db_match = models.Match(**match.model_dump())
    db.add(db_match)
    db.commit()
    db.refresh(db_match)
    return db_match


def set_result(db: Session, db_match: models.Match, result: schemas.MatchResult) -> models.Match:
    db_match.home_score = result.home_score
    db_match.away_score = result.away_score
    db_match.status = models.FINISHED
    db.commit()
    db.refresh(db_match)
    return db_match


def get_votes(db: Session, match_id: int) -> schemas.Votes:
    # Community vote: share of predictions backing a home win, draw or an away win (one GROUP BY query)
    home, away = models.Prediction.home_score, models.Prediction.away_score
    outcome = case((home > away, 1), (home == away, 0), else_=-1)
    rows = (db.query(outcome, func.count(models.Prediction.id))
            .filter(models.Prediction.match_id == match_id)
            .group_by(outcome)
            .all())
    counts = {int(sign): count for sign, count in rows}
    total = sum(counts.values())

    def share(sign: int) -> float:
        return round(100 * counts.get(sign, 0) / total, 1) if total else 0.0
    return schemas.Votes(match_id=match_id, total=total, home_win=share(1), draw=share(0), away_win=share(-1))
