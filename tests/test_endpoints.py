"""
Integration tests for the API: general endpoints, prediction CRUD, input validation and admin security
"""
import random
import string
from datetime import datetime, timedelta, timezone
from app.library import MODEL_NAME

ADMIN = {"X-Admin-Key": "test-admin-key"}


def random_string(length=8):
    return "".join(random.choices(string.ascii_lowercase, k=length))


def create_match(client, days_from_now=30, home=1, away=2):
    """Creates a match; a negative days_from_now gives one that has already kicked off."""
    kickoff = (datetime.now(timezone.utc) + timedelta(days=days_from_now)).isoformat()
    response = client.post("/admin/matches", headers=ADMIN,
                           json={"gameweek": 38, "home_team_id": home, "away_team_id": away, "kickoff": kickoff})
    assert response.status_code == 201
    return response.json()


def predict(client, match_id, home_score=2, away_score=1, username=None):
    return client.post("/predictions", json={"username": username or random_string(), "match_id": match_id,
                                             "home_score": home_score, "away_score": away_score})


# General endpoints

def test_docs_returns_200(client):
    assert client.get("/docs").status_code == 200


def test_root_returns_200(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "PundIt" in response.json()["message"]


# Teams and matches

def test_seed_creates_20_teams(client):
    response = client.get("/teams")
    assert response.status_code == 200
    assert len(response.json()) == 20


def test_real_names_are_never_returned(client):
    team = client.get("/teams/1").json()
    assert "real_name" not in team
    match = client.get("/matches/1").json()
    assert "real_name" not in match["home_team"] and "real_name" not in match["away_team"]


def test_unknown_team_returns_404(client):
    assert client.get("/teams/9999").status_code == 404


def test_matches_filter_by_gameweek(client):
    response = client.get("/matches", params={"gameweek": 1})
    assert response.status_code == 200
    matches = response.json()
    assert len(matches) == 10
    assert all(m["gameweek"] == 1 for m in matches)


def test_seeded_past_gameweeks_have_results(client):
    finished = client.get("/matches", params={"finished": True}).json()
    assert len(finished) >= 50
    assert all(m["status"] == "finished" and m["home_score"] is not None for m in finished)


def test_unknown_match_returns_404(client):
    assert client.get("/matches/99999").status_code == 404


# Prediction CRUD

def test_create_read_update_delete_prediction(client):
    match = create_match(client)
    username = random_string()

    created = predict(client, match["id"], 2, 1, username)
    assert created.status_code == 201
    prediction_id = created.json()["id"]

    read = client.get(f"/predictions/{prediction_id}")
    assert read.status_code == 200
    assert read.json()["username"] == username

    listed = client.get("/predictions", params={"username": username})
    assert [p["id"] for p in listed.json()] == [prediction_id]

    updated = client.put(f"/predictions/{prediction_id}", json={"home_score": 0, "away_score": 0})
    assert updated.status_code == 200
    assert (updated.json()["home_score"], updated.json()["away_score"]) == (0, 0)

    assert client.delete(f"/predictions/{prediction_id}").status_code == 204
    assert client.get(f"/predictions/{prediction_id}").status_code == 404


def test_unknown_prediction_returns_404(client):
    assert client.get("/predictions/99999").status_code == 404
    assert client.put("/predictions/99999", json={"home_score": 1, "away_score": 1}).status_code == 404
    assert client.delete("/predictions/99999").status_code == 404


def test_prediction_for_unknown_match_returns_404(client):
    assert predict(client, 99999).status_code == 404


# Input validation

def test_negative_score_returns_422(client):
    match = create_match(client)
    assert predict(client, match["id"], home_score=-1).status_code == 422


def test_score_above_20_returns_422(client):
    match = create_match(client)
    assert predict(client, match["id"], away_score=25).status_code == 422


def test_short_username_returns_422(client):
    match = create_match(client)
    assert predict(client, match["id"], username="a").status_code == 422


def test_missing_field_returns_422(client):
    response = client.post("/predictions", json={"username": random_string(), "home_score": 1, "away_score": 1})
    assert response.status_code == 422


def test_update_with_invalid_score_returns_422(client):
    match = create_match(client)
    prediction_id = predict(client, match["id"]).json()["id"]
    assert client.put(f"/predictions/{prediction_id}", json={"home_score": 21, "away_score": 0}).status_code == 422


def test_team_cannot_play_itself_returns_422(client):
    kickoff = (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()
    response = client.post("/admin/matches", headers=ADMIN,
                           json={"gameweek": 38, "home_team_id": 3, "away_team_id": 3, "kickoff": kickoff})
    assert response.status_code == 422


# Business rules

def test_duplicate_prediction_returns_409(client):
    match = create_match(client)
    username = random_string()
    assert predict(client, match["id"], username=username).status_code == 201
    assert predict(client, match["id"], username=username).status_code == 409


def test_prediction_after_kickoff_returns_403(client):
    match = create_match(client, days_from_now=-1)
    assert match["locked"] is True
    assert predict(client, match["id"]).status_code == 403


def test_edit_and_delete_locked_once_result_entered(client):
    match = create_match(client)
    prediction_id = predict(client, match["id"]).json()["id"]
    client.put(f"/admin/matches/{match['id']}/result", headers=ADMIN, json={"home_score": 1, "away_score": 0})
    assert client.put(f"/predictions/{prediction_id}", json={"home_score": 1, "away_score": 0}).status_code == 403
    assert client.delete(f"/predictions/{prediction_id}").status_code == 403


# Admin security

def test_admin_call_without_key_returns_401(client):
    kickoff = (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()
    response = client.post("/admin/matches",
                           json={"gameweek": 38, "home_team_id": 1, "away_team_id": 2, "kickoff": kickoff})
    assert response.status_code == 401


def test_admin_call_with_wrong_key_returns_401(client):
    response = client.put("/admin/matches/1/result", headers={"X-Admin-Key": "wrong"},
                          json={"home_score": 1, "away_score": 1})
    assert response.status_code == 401


# Model predictions, votes and leaderboard

def test_model_prediction(client):
    match = create_match(client)
    response = client.get(f"/matches/{match['id']}/model")
    assert response.status_code == 200
    pick = response.json()
    assert abs(pick["home_win"] + pick["draw"] + pick["away_win"] - 100) < 0.5
    assert 0 <= pick["home_score"] <= 20


def test_votes_show_community_split(client):
    match = create_match(client)
    predict(client, match["id"], 2, 0)
    predict(client, match["id"], 1, 1)
    votes = client.get(f"/matches/{match['id']}/votes").json()
    assert votes["total"] == 2
    assert (votes["home_win"], votes["draw"], votes["away_win"]) == (50.0, 50.0, 0.0)


def test_leaderboard_contains_the_model(client):
    response = client.get("/leaderboard")
    assert response.status_code == 200
    assert MODEL_NAME in [row["name"] for row in response.json()]


def test_result_awards_points_on_the_leaderboard(client):
    match = create_match(client)
    username = random_string()
    prediction_id = predict(client, match["id"], 3, 1, username).json()["id"]
    response = client.put(f"/admin/matches/{match['id']}/result", headers=ADMIN,
                          json={"home_score": 3, "away_score": 1})
    assert response.status_code == 200

    assert response.json()["status"] == "finished"
    assert client.get(f"/predictions/{prediction_id}").json()["points"] == 3
    rows = {row["name"]: row for row in client.get("/leaderboard").json()}
    assert rows[username]["points"] == 3 and rows[username]["exact"] == 1
    ranks = [row["rank"] for row in rows.values()]
    assert sorted(ranks) == list(range(1, len(ranks) + 1))
