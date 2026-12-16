"""
The Pydantic schemas: what the API accepts and sends back.

This is also where the input rules live, like scores having to be 0-20 and usernames
2-30 characters, so bad requests get a 422 before they reach the database.
"""
from datetime import datetime, timezone
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Score = Field(..., ge=0, le=20, description="Goals, 0 to 20")


def to_utc(value: datetime) -> datetime:
    # Store every kick off as naive UTC, whatever time zone it was sent in
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def mark_utc(value: datetime) -> datetime:
    # Send times back marked as UTC, the browser converts them to local time
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


# Teams
class TeamOut(BaseModel):
    # real_name is deliberately left out: it stays in the database and is never sent
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    short_name: str
    city: str
    stadium: str
    capacity: int
    surface: str
    colour: str


# Matches
class MatchCreate(BaseModel):
    gameweek: int = Field(..., ge=1, le=38)
    home_team_id: int = Field(..., ge=1)
    away_team_id: int = Field(..., ge=1)
    kickoff: datetime

    @field_validator("kickoff")
    @classmethod
    def kickoff_in_utc(cls, value: datetime) -> datetime:
        return to_utc(value)

    @model_validator(mode="after")
    def different_teams(self):
        if self.home_team_id == self.away_team_id:
            raise ValueError("A team cant play itself")
        return self


class MatchResult(BaseModel):
    home_score: int = Score
    away_score: int = Score


class MatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    gameweek: int
    kickoff: datetime
    home_team: TeamOut
    away_team: TeamOut
    home_score: Optional[int]
    away_score: Optional[int]
    status: str
    finished: bool
    locked: bool

    @field_validator("kickoff")
    @classmethod
    def kickoff_marked_utc(cls, value: datetime) -> datetime:
        return mark_utc(value)


class Votes(BaseModel):
    # What the community predicted for a match as percentages
    match_id: int
    total: int
    home_win: float
    draw: float
    away_win: float


class ModelPrediction(BaseModel):
    # The models pick for a match (library.predict)
    model_config = ConfigDict(from_attributes=True)
    match_id: int
    home_score: int  # The models most likely score
    away_score: int
    home_win: float
    draw: float
    away_win: float
    expected_home: float
    expected_away: float


# Predicitons
class PredictionCreate(BaseModel):
    # 2-30 letters, digits, dots, dashes or underscores (no spaces)
    username: str = Field(..., min_length=2, max_length=30, pattern=r"^[A-Za-z0-9_.\-]+$")
    match_id: int = Field(..., ge=1)
    home_score: int = Score
    away_score: int = Score


class PredicitonUpdate(BaseModel):
    home_score: int = Score
    away_score: int = Score


class PredicitionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    match_id: int
    home_score: int
    away_score: int
    points: Optional[int] = None  # Filled in one the match has a result


# Leaderboard
class LeaderboardRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    rank: int
    name: str
    points: int
    exact: int
    right_results: int
    played: int
    is_model: bool
