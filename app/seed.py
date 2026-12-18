"""
Fills an empty database with the 20 clubs and a full season of fixtures.

The clubs are inspired by real Premier League clubs and details inspired by FotMobs style

It runs every time the app starts but does nothing if the teams are already there.
Because every deploy builds a new EC2 server that connects tothe same RDS database,
dont want the clubs added twice.

Gameweeks 1-15 are dated in the past and get simulated results, so the Model has
form to learn from. Gameweek 16 onwards is in the future and open for predictions.
"""
import math
import random
from datetime import timedelta
from sqlalchemy.orm import Session
from . import models

# The 20 fictional clubs, read by position in this order. real_name is stored but never returned
FIELDS = ("name", "short_name", "real_name", "city", "stadium", "capacity", "surface", "colour")
CLUBS = [
    ["Highbury Cannons", "HBC", "Arsenal", "London", "Cannon Park", 60000, "Hybrid grass", "#DB0007"],
    ["Midlands Claret", "MDC", "Aston Villa", "Birmingham", "Claret Park", 42000, "Hybrid grass", "#670E36"],
    ["South Coast Cherries", "SCC", "Bournemouth", "Bournemouth", "Cherry Lane", 11000, "Hybrid grass", "#DA291C"],
    ["Thames Bees", "THB", "Brentford", "London", "Hive Stadium", 17000, "Hybrid grass", "#E30613"],
    ["Seaside Gulls", "SSG", "Brighton & Hove Albion", "Brighton", "Gull Bay Stadium", 31000, "Hybrid grass",
     "#0057B8"],
    ["Blue Lions", "BLL", "Chelsea", "London", "Lion's Bridge", 40000, "Hybrid grass", "#034694"],
    ["Sky Elephants", "SKE", "Coventry City", "Coventry", "Elephant Arena", 32000, "Hybrid grass", "#59CBE8"],
    ["South London Eagles", "SLE", "Crystal Palace", "London", "Eagle's Nest", 25000, "Hybrid grass", "#1B458F"],
    ["Mersey Toffees", "MRT", "Everton", "Liverpool", "Dockside Stadium", 52000, "Hybrid grass", "#003399"],
    ["Riverside Cottagers", "RVC", "Fulham", "London", "The Riverside Cottage", 29000, "Hybrid grass", "#CC0000"],
    ["Humber Tigers", "HMT", "Hull City", "Hull", "Tiger Den", 25000, "Hybrid grass", "#F5A12D"],
    ["East Anglia Tractors", "EAT", "Ipswich Town", "Ipswich", "Tractor Field", 30000, "Hybrid grass", "#0044A9"],
    ["Yorkshire Whites", "YKW", "Leeds United", "Leeds", "White Rose Ground", 37000, "Hybrid grass", "#FFCD00"],
    ["Merseyside Reds", "MSR", "Liverpool", "Liverpool", "Red Kop Stadium", 61000, "Hybrid grass", "#C8102E"],
    ["Manchester Skyline", "MSK", "Manchester City", "Manchester", "Skyline Arena", 61000, "Hybrid grass", "#6CABDD"],
    ["Manchester Devils", "MDV", "Manchester United", "Manchester", "Devil's Theatre", 74000, "Hybrid grass",
     "#DA291C"],
    ["Tyneside Magpies", "TYM", "Newcastle United", "Newcastle", "Magpie Park", 52000, "Hybrid grass", "#241F20"],
    ["Trent Foresters", "TRF", "Nottingham Forest", "Nottingham", "Trentside Ground", 30000, "Hybrid grass", "#DD0000"],
    ["Wearside Cats", "WSC", "Sunderland", "Sunderland", "Wearside Lights", 49000, "Hybrid grass", "#EB172B"],
    ["Lilywhite Cockerels", "LWC", "Tottenham Hotspur", "London", "Cockerel Stadium", 62000, "Hybrid grass", "#132257"],
]

# Strength from 1 to 5, used to make the seeded past results realistic
RATINGS = {
    "HBC": 5, "MSR": 5, "MSK": 5, "BLL": 4, "MDC": 4, "TYM": 4, "MDV": 4, "LWC": 4,
    "SSG": 3, "THB": 3, "SCC": 3, "SLE": 3, "MRT": 3, "RVC": 3, "TRF": 3, "YKW": 3,
    "SKE": 2, "HMT": 2, "EAT": 2, "WSC": 2,
}

PAST_GAMEWEEKS = 15
# Kick offs inside a gameweek (10 matches):
# Sat 12:30, five at Sat 15:00, Sat 17:30, Sat 20:00, Sun 14:00, Sun 16:30
SLOTS = (
    [timedelta(hours=12, minutes=30)]
    + [timedelta(hours=15)] * 5
    + [timedelta(hours=17, minutes=30), timedelta(hours=20)]
    + [timedelta(days=1, hours=14), timedelta(days=1, hours=16, minutes=30)]
)


def round_robin(team_ids):
    # Every team plays every other team once
    ids = list(team_ids)
    rounds = []
    for r in range(len(ids) - 1):
        pairs = []
        for i in range(len(ids) // 2):
            home, away = ids[i], ids[-1 - i]
            # the fixed team alternates every round, the others by board position (9-10 home games each)
            keep = (r % 2 == 0) if i == 0 else (i % 2 == 1)
            pairs.append((home, away) if keep else (away, home))
        rounds.append(pairs)
        ids = [ids[0]] + [ids[-1]] + ids[1:-1]  # rotate everyone except the first team
    return rounds


def poisson_sample(lam: float, rng: random.Random) -> int:
    # A random number of goals with mean lam (Knuths method)
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def seed(db: Session) -> None:
    if db.query(models.Team).count() > 0:
        return

    ratings = {}
    for club in CLUBS:
        team = models.Team(**dict(zip(FIELDS, club)))
        db.add(team)
        db.flush()
        ratings[team.id] = RATINGS.get(team.short_name, 3)

    rng = random.Random(42)  # Same "past results" every time

    # The first open gameweek is the next Saturday at least two days away
    today = models.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    days_to_saturday = (5 - today.weekday()) % 7
    if days_to_saturday < 2:
        days_to_saturday += 7
    first_open = today + timedelta(days=days_to_saturday)
    # Remaining season (38 gameweeks)
    first_half = round_robin(sorted(ratings))
    season = first_half + [[(away, home) for home, away in pairs] for pairs in first_half]
    for index, pairs in enumerate(season, start=1):
        week_start = first_open + timedelta(weeks=index - PAST_GAMEWEEKS - 1)
        for slot, (home, away) in zip(SLOTS, pairs):
            match = models.Match(gameweek=index, home_team_id=home, away_team_id=away, kickoff=week_start + slot)
            if index <= PAST_GAMEWEEKS:
                diff = ratings[home] - ratings[away]
                match.home_score = poisson_sample(max(0.3, 1.45 + 0.3 * diff), rng)
                match.away_score = poisson_sample(max(0.3, 1.15 - 0.3 * diff), rng)
                match.status = models.FINISHED
            db.add(match)
    db.commit()
