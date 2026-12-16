"""
The database tables: teams, matches and predictions.
"""
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship
from .database import Base

SCHEDULED = "scheduled"     # Match.status before the admin enters the result
FINISHED = "finished"       # Match.status once it has a result


def utcnow() -> datetime:
    # The current time in UTC
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Team(Base):
    __tablename__ = "teams"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(60), unique=True, nullable=False)
    short_name = Column(String(3), nullable=False)
    real_name = Column(String(60), nullable=False)  # Internal only, never returned by the API
    city = Column(String(60), nullable=False)
    stadium = Column(String(80), nullable=False)
    capacity = Column(Integer, nullable=False)
    surface = Column(String(30), nullable=False)
    colour = Column(String(7), nullable=False) 


class Match(Base):
    __tablename__ = "matches"
    id = Column(Integer, primary_key=True, index=True)
    gameweek = Column(Integer, nullable=False, index=True)
    home_team_id = Column(Integer, ForeignKey("teams.id"), nullable=False)
    away_team_id = Column(Integer, ForeignKey("teams.id"), nullable=False)
    kickoff = Column(DateTime, nullable=False) # UTC
    home_score = Column(Integer, nullable=True) # Null until the admin enters result
    away_score = Column(Integer, nullable=True) 
    status = Column(String(20), nullable=False, default=SCHEDULED, index=True)
    home_team = relationship("Team", foreign_keys=[home_team_id], lazy="joined")
    away_team = relationship("Team", foreign_keys=[away_team_id], lazy="joined")
    predictions = relationship("Prediction", back_populates="match", cascade="all, delete-orphan")

    @property
    def finished(self) -> bool:
        return self.status == FINISHED

    @property
    def locked(self) -> bool:
        # No new, edited or deleted predictions once the match has kicked off or has a result
        return self.finished or self.kickoff <= utcnow()


class Prediction(Base):
    __tablename__ = "predictions"
    # One prediction per user per match, duplicates are rejected by the database
    __table_args__ = (UniqueConstraint("username", "match_id", name="uq_prediction_user_match"),)
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(30), nullable=False, index=True)
    match_id = Column(Integer, ForeignKey("matches.id"), nullable=False)
    home_score = Column(Integer, nullable=False)
    away_score = Column(Integer, nullable=False)

    match = relationship("Match", back_populates="predictions")

