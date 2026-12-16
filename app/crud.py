"""
All the database queries live here, so main.py only has to deal with HTTP
(requests, responses and status codes). The Repository pattern.
"""
from typing import List, Optional
from sqlalchemy import case, func
from sqlalchemy.orm import Session
from . import library, models, schemas


# Each function takes the db session from get_db and returns models or None
# Teams
def get_teams(db: Session) -> List[models.Team]:
    return db.query(models.Team).order_by(models.Team.name).all()


def get_team(db: Session, team_id: int) -> Optional[models.Team]:
    # Look up one row by its primary key, None if it doesn't exist
    return db.get(models.Team, team_id)


# Matches
def get_matches(db: Session, gameweek: Optional[int] = None, finished: Optional[bool] = None) -> List[models.Match]:
    # All matches, filtered by gameweek and by whether they have a result
    query = db.query(models.Match)
    if gameweek is not None:
        query = query.filter(models.Match.gameweek == gameweek)
    # finished=True: matches with a result, False: ones still to play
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


# Predictions
def get_predictions(db: Session, username: Optional[str] = None,
                    match_id: Optional[int] = None) -> List[models.Prediction]:
    query = db.query(models.Prediction)
    if username:
        query = query.filter(func.lower(models.Prediction.username) == username.strip().lower())
    if match_id is not None:
        query = query.filter(models.Prediction.match_id == match_id)
    return query.order_by(models.Prediction.match_id, models.Prediction.id).all()


def get_prediction(db: Session, prediction_id: int) -> Optional[models.Prediction]:
    return db.get(models.Prediction, prediction_id)


def find_prediction(db: Session, username: str, match_id: int) -> Optional[models.Prediction]:
    # Used to stop the same user predicting a match more than once
    return (db.query(models.Prediction).filter(models.Prediction.username == username,
                                               models.Prediction.match_id == match_id).first())


def create_prediction(db: Session, prediction: schemas.PredictionCreate) -> models.Prediction:
    # Add, save then refresh so the new row has its id
    db_prediction = models.Prediction(**prediction.model_dump())
    db.add(db_prediction)
    db.commit()
    db.refresh(db_prediction)
    return db_prediction


def update_prediction(db: Session, db_prediction: models.Prediction,
                      changes: schemas.PredictionUpdate) -> models.Prediction:
    db_prediction.home_score = changes.home_score
    db_prediction.away_score = changes.away_score
    db.commit()
    db.refresh(db_prediction)
    return db_prediction


def delete_prediction(db: Session, db_prediction: models.Prediction) -> None:
    db.delete(db_prediction)
    db.commit()


# Library inputs
def to_match_data(m: models.Match) -> library.MatchData:
    # Only pass goals for finished matches, so model cant see results early
    if m.finished:
        return library.MatchData(m.id, m.home_team_id, m.away_team_id, m.kickoff, m.home_score, m.away_score)
    return library.MatchData(m.id, m.home_team_id, m.away_team_id, m.kickoff)


def all_match_data(db: Session) -> List[library.MatchData]:
    return [to_match_data(m) for m in db.query(models.Match).all()]


def get_leaderboard(db: Session) -> List[library.Standing]:
    # Join predictions to their matches so the library can score them
    rows = (db.query(models.Prediction.username, models.Prediction.match_id,
                     models.Prediction.home_score, models.Prediction.away_score)
            .join(models.Match, models.Prediction.match_id == models.Match.id).all())
    predictions = [library.PredictionData(*row) for row in rows]
    return library.leaderbaord(predictions, all_match_data(db))
