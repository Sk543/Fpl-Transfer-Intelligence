"""Clearly-labelled fictional data to demonstrate the interface offline."""
import random


def make_demo():
    rng = random.Random(42)
    clubs = ["Northbridge", "Westport", "Eastfield", "Southhaven", "City Vale",
             "Hillford", "River Town", "Coast United"]
    teams = [{"id": i + 1, "name": n, "short_name": n[:3].upper()} for i, n in enumerate(clubs)]
    events = [{"id": gw, "finished": gw < 14, "is_current": gw == 13,
               "is_next": gw == 14} for gw in range(1, 39)]
    players = []
    pid = 1
    for club in teams:
        for pos, amount in ((1, 2), (2, 5), (3, 5), (4, 3)):
            for idx in range(amount):
                price = (42 if pos == 1 else 40 if pos == 2 else 45 if pos == 3 else 50) + rng.randrange(35)
                form = round(rng.uniform(1.2, 8.5), 1)
                players.append({"id": pid, "web_name": f"{club['short_name']}-{pos}{idx+1}",
                                "team": club["id"], "element_type": pos, "now_cost": price,
                                "form": str(form), "points_per_game": str(round(form * rng.uniform(0.7, 1.15), 1)),
                                "total_points": round(form * 10), "minutes": rng.randint(550, 1120),
                                "status": "a", "chance_of_playing_next_round": 100})
                pid += 1
    fixtures = []
    for gw in range(14, 20):
        for offset in range(4):
            h = ((offset + gw) % 8) + 1
            a = ((offset + gw + 4) % 8) + 1
            fixtures.append({"event": gw, "team_h": h, "team_a": a,
                             "team_h_difficulty": rng.randint(2, 5),
                             "team_a_difficulty": rng.randint(2, 5), "finished": False})
    # Standard 2 GK / 5 DEF / 5 MID / 3 FWD, max 3 from any club
    selected = []
    club_counts = {}
    for pos, count in ((1, 2), (2, 5), (3, 5), (4, 3)):
        for p in players:
            if p["element_type"] != pos or club_counts.get(p["team"], 0) >= 3 or p["id"] in selected:
                continue
            selected.append(p["id"])
            club_counts[p["team"]] = club_counts.get(p["team"], 0) + 1
            if len([x for x in selected if next(z for z in players if z["id"] == x)["element_type"] == pos]) >= count:
                break
    return {"events": events, "teams": teams, "elements": players}, fixtures, set(selected)
