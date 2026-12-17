# PundIt backend

A football prediction league API built with FastAPI. Users predict scores for fixtures between
20 clubs and compete on a leaderboard against The Model, a Poisson-based predictor.

Front-end: `pundit-frontend` · Deployment (Terraform + GitHub Actions): `pundit-deployment`

## Run locally

```bash
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
export ADMIN_KEY=change-me  # Windows PowerShell: $env:ADMIN_KEY="change-me"
python -m uvicorn app.main:app --reload
```

Open http://localhost:8000/docs. Without `DATABASE_URL` the app uses a local SQLite file
(`pundit.db`); on AWS, `DATABASE_URL` points at PostgreSQL on RDS. Tables are created and seeded
on start up: gameweeks 1-15 are played with simulated results, gameweek 16 onwards is open for predictions.

On Windows with Smart App Control, run tools as `python -m flake8` / `python -m pytest`, and if
SQLAlchemy's compiled files are blocked, reinstall it without them:
`$env:DISABLE_SQLALCHEMY_CEXT="1"; pip install --force-reinstall --no-deps --no-binary sqlalchemy sqlalchemy==2.1.10`

## Endpoints

| Method | Path | What it does |
|---|---|---|
| GET | `/` | Welcome message |
| GET | `/teams`, `/teams/{id}` | Clubs (stadium, city, capacity, colours) |
| GET | `/matches?gameweek=&finished=` | Fixtures, filtered by gameweek / result |
| GET | `/matches/{id}` | One fixture |
| GET | `/matches/{id}/votes` | Community split: home win / draw / away win % |
| GET | `/matches/{id}/model` | The Model's pick and probabilities |
| GET | `/predictions?username=&match_id=` | Predictions, with points once the match has a result |
| POST | `/predictions` | Create (409 if repeated, 403 after kick-off) |
| GET | `/predictions/{id}` | Read |
| PUT | `/predictions/{id}` | Update (403 after kick-off) |
| DELETE | `/predictions/{id}` | Delete (403 after kick-off) |
| GET | `/leaderboard` | Users and The Model, ranked |
| POST | `/admin/matches` | Admin: create a fixture (needs `X-Admin-Key`) |
| PUT | `/admin/matches/{id}/result` | Admin: enter a result (needs `X-Admin-Key`) |

Predictions use `username, match_id, home_score, away_score`; scores must be 0-20 (otherwise 422).
Scoring: 3 points for the exact score, 1 for the right result. A match's `status` is `scheduled` until
the admin enters the result, then `finished`. Each team's `real_name` is stored but never returned.

## Tests and linting

```bash
python -m flake8 app tests scripts
python -m pytest -v tests
```

`tests/test_library.py` has unit tests for the library; `tests/test_endpoints.py` has integration
and input-validation tests. GitHub Actions (`.github/workflows/ci.yml`) runs both on every push to main.

## Layout

```
app/
  main.py       routes (HTTP only), admin key check, CORS, logging to server.log
  crud.py       all database queries (Repository pattern)
  database.py   engine + session factory (Singleton), get_db for dependency injection
  models.py     SQLAlchemy tables: teams, matches, predictions
  schemas.py    Pydantic request/response models and validation
  library.py    Poisson predictor, scoring rule, The Model as a player
  seed.py       20 clubs and a season of fixtures
scripts/
  load_mockaroo.py   loads MOCK_DATA.csv through the API
tests/
```

## Load test data

Put `MOCK_DATA.csv` in `scripts/`, then:

```bash
python scripts/load_mockaroo.py                          # local
python scripts/load_mockaroo.py http://<elastic-ip>:8000 # deployed
```