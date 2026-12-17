"""
Loads Mockaroo test predictions (MOCK_DATA.csv) into PundIt through the API

python scripts/load_mockaroo.py                          # local API
python scripts/load_mockaroo.py http://<elastic-ip>:8000 # deployed API

Predictions are spread across the next open gameweek instead of using the
match IDs from the CSV (about 10 predictions per match).
Rejected predictions (422 or 409) are counted and skipped.
"""
import csv
import os
import sys
import httpx

CSV_PATH = os.path.join(os.path.dirname(__file__), "MOCK_DATA.csv")


def main():
    api = (sys.argv[1] if len(sys.argv) > 1 else os.getenv("API_URL", "http://localhost:8000")).rstrip("/")
    with httpx.Client(base_url=api, timeout=10) as client:
        open_matches = [m for m in client.get("/matches", params={"finished": False}).json() if not m["locked"]]
        if not open_matches:
            sys.exit("No open matches: create some future fixtures with POST /admin/matches first.")
        next_gameweek = open_matches[0]["gameweek"]
        targets = [m for m in open_matches if m["gameweek"] == next_gameweek]
        print(f"Loading into gameweek {next_gameweek} ({len(targets)} matches) at {api}")

        counts = {}
        with open(CSV_PATH, newline="", encoding="utf-8") as f:
            for i, row in enumerate(csv.DictReader(f)):
                body = {
                    "username": row["username"],
                    "match_id": targets[i % len(targets)]["id"],  # use an open match instead
                    "home_score": int(row["home_score"]),
                    "away_score": int(row["away_score"]),
                }
                status = client.post("/predictions", json=body).status_code
                counts[status] = counts.get(status, 0) + 1

    print("Results by status code:", dict(sorted(counts.items())))


if __name__ == "__main__":
    main()
