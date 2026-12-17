"""
The PundIt API routes.

The database queries are in crud.py and the prediction maths is in library.py,
this file only deals with requests, responses and status codes.

Run it locally: python -m uvicorn app.main:app --reload
Then open: http://127.0.0.1:8000/docs
"""
import logging
import os
import secrets
from contextlib import asynccontextmanager
from typing import List, Optional
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Response, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from . import crud, library, models, schemas, seed
from .database import Base, SessionLocal, engine, get_db

# Log to server.log and the terminal, every action is recorded
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler("sever.log"), logging.StreamHandler()]
)
log = logging.getLogger("pundit")
logging.getLogger("httpx").setLevel(logging.WARNING)  # Keep the test clients request out of server.log


@asynccontextmanager
async def lifespan(app: FastAPI):
    # On start: creat the tables, then seed them
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed.seed(db)
    log.info("PundIt started")
    yield


app = FastAPI(
    title="PundIt API",
    description="Football prediction league: predict scores and try to beat the Model.",
    version="1.0.0",
    lifespan=lifespan,
)

# The React frontend runs on another origin(http://localhost:5173), the browser needs CORS
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


# Admin key check
def require_admin(x_admin_key: Optional[str] = Header(None, description="Admin key")) -> None:
    # Admin routes need an X-Admin-Key header matching the ADMIN_KEY environment variable
    # If ADMIN_KEY isn't set, every admin call is refused
    expected = os.getenv("ADMIN_KEY", "")
    if not expected or not x_admin_key or not secrets.compare_digest(x_admin_key, expected):
        log.warning("Rejected admin: missing or wrong X-Admin-Key")
        raise HTTPException(status_code=401, detail="Missing or incorrect admin key")


def match_or_404(db: Session, match_id: int) -> models.Match:
    match = crud.get_match(db, match_id)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found")
    return match


def prediction_or_404(db: Session, prediction_id: int) -> models.Prediction:
    prediction = crud.get_prediction(db, prediction_id)
    if prediction is None:
        raise HTTPException(status_code=404, detail="Prediction not found")
    return prediction


# Shared rule: no predictions can be added, edited or deleted once match starts
def check_open(match: models.Match) -> None:
    if match.locked:
        raise HTTPException(status_code=403, detail="Predictions for this match are closed")


def with_points(prediction: models.Prediction) -> schemas.PredicitionOut:
    out = schemas.PredicitionOut.model_validate(prediction)
    match = prediction.match
    if match is not None and match.finished:
        out.points = library.points(prediction.home_score, prediction.away_score,
                                    match.home_score, match.away_score)
    return out


# General
@app.get("/")
def root():
    return {"message": "Welcome to PundIt. Can you beat the Model?", "docs": "/docs"}


# Teams
@app.get("/teams", response_model=List[schemas.TeamOut])
def list_teams(db: Session = Depends(get_db)):
    return crud.get_teams(db)


@app.get("/teams/{team_id}", response_model=schemas.TeamOut)
def get_team(team_id: int, db: Session = Depends(get_db)):
    team = crud.get_teams(db, team_id)
    if team is None:
        raise HTTPException(status_code=404, detail="Team not found")
    return team


# Matches
@app.get("/matches", respons_model=List[schemas.MatchOut])
def list_matches(gameweek: Optional[int] = Query(None, ge=1, le=38),
                 finished: Optional[bool] = None,
                 db: Session = Depends(get_db)):
    return crud.get_matches(db, gameweek=gameweek, finished=finished)


@app.get("/matches/{match_id}", response_model=schemas.MatchOut)
def get_match(match_id: int, db: Session = Depends(get_db)):
    return match_or_404(db, match_id)
+

@app.get("/matches/{match_id}/votes", respons_model=schemas.Votes)
def get_votes(match_id: int, db: Session = Depends(get_db)):
    match_or_404(db, match_id)
    return crud.get_votes(db, match_id)


# The models prediction for a match
@app.get("/matches/{match_id}/model", response_model=schemas.ModelPrediction)
def get_model_prediction(match_id: int, db: Session = Depends(get_db)):
    match = match_or_404(db, match_id)
    pick = library.pick_for(crud.to_match_data(match), crud.all_match_data(db))
    return schemas.ModelPrediction(
        match_id=match_id, home_score=pick.home_goals, away_score=pick.away_goals,
        home_win=pick.home_win, draw=pick.draw, away_win=pick.away_win,
        expected_home=pick.expected_home, expected_away=pick.expected_away,
    )


# Admin
# Admin only: Depends runs the key check before the route 
@app.post("/admin/matches", response_model=schemas.MatchOut, status_code=201, dependencies=[Depends(require_admin)])
def create_match(match: schemas.MatchCreate, db: Session = Depends(get_db)):
    for team_id in (match.home_team_id, match.away_team_id):
        if crud.get_teams(db, team_id) is None:
            raise HTTPException(status_code=404, detail=f"Team {team_id} not found")
    db_match = crud.create_match(db, match)
    log.info("ADMIN created match %s: team %s v team %s, gameweek %s, kick-off %s",
             db_match.id, match.home_team_id, match.away_team_id, match.gameweek, match.kickoff)
    return db_match


@app.get("/admin/matches/{matche_id}/result", response_model=schemas.MatchOut,
         dependencies=[Depends(require_admin)])
def enter_result(match_id: int, result: schemas.MatchResult, db: Session = Depends(get_db)):
    match = match_or_404(db, match_id)
    db_match = crud.set_result(db, match, result)
    log.info("ADMIN entered a result for match %s: %s-%s", match_id, result.home_score, result.away_score)
    return db_match


# Predictions (CRUD)
@app.get("/predictions", response_model=List[schemas.PredicitionOut])
def list_predictions(username: Optional[str] = None, match_id: Optional[int] = None,
                     db: Session = Depends(get_db)):
    return [with_points(p) for p in crud.get_predictions(db, username=username, match_id=match_id)]


@app.get("/predictions{prediction_id}", response_model=schemas.PredicitionOut)
def get_prediction(prediction_id: int, db: Session = Depends(get_db)):
    return with_points(prediction_or_404(db, prediction_id))


# Checks in order: match exists, match open, not alrady predicted
@app.post("/predictions", response_model=schemas.PredictionOut, status_code=201)
def create_prediction(prediction: schemas.PredictionCreate, db: Session = Depends(get_db)):
    match = match_or_404(db, prediction.match_id)
    check_open(match)
    if crud.find_prediction(db, prediction.username, prediction.match_id):
        raise HTTPException(status_code=409, detail="You have already predicted this match. Edit it instead.")
    try:
        db_prediction = crud.create_prediction(db, prediction)
    except IntegrityError:  # Two requests at once: the unique constraint catches it
        db.rollback()
        raise HTTPException(status_code=409, detail="You have already predicted this match. Edit it instead.")
    log.info("Created prediction %s: %s predicts %s-%s for match %s", db_prediction.id, prediction.username,
             prediction.home_score, prediction.away_score, prediction.match_id)
    return with_points(db_prediction)


@app.put("/predictions/{prediction_id}", response_model=schemas.PredicitionOut)
def update_prediction(prediction_id: int, changes: schemas.PredicitionUpdate, db: Session = Depends(get_db)):
    db_prediction = prediction_or_404(db, prediction_id)
    check_open(db_prediction.match)
    db_prediction = crud.update_prediction(db, db_prediction, changes)
    log.info("Updated prediction %s to %s-%s", prediction_id, changes.home_score, changes.away_score)
    return with_points(db_prediction)


# 204, the content was deleted so theres nothing to send back
@app.delete("/predictions/{prediction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_prediction(prediction_id: int, db: Session = Depends(get_db)):
    db_prediction = prediction_or_404(db, prediction_id)
    check_open(db_prediction.match)
    crud.delete_prediction(db, db_prediction)
    log.info("Deleted prediction %s", prediction_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# Leaderboard
# Rank 1 is the top
@app.get("/leaderboard", response_model=List[schemas.LeaderboardRow])
def leaderboard(db: Session = Depends(get_db)):
    standings = crud.get_leaderboard(db)
    return [schemas.LeaderboardRow(rank=i, **row.__dict__) for i, row in enumerate(standings, start=1)]
