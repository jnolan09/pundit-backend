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
