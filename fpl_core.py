"""Transparent FPL analytics and one-transfer recommendation logic.

Uses public, read-only Fantasy Premier League endpoints; no login or trades.
The scoring formula is a heuristic, NOT a calibrated points forecast.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import requests

BASE_URL = "https://fantasy.premierleague.com/api"
POSITION_NAMES = {1: "Goalkeeper", 2: "Defender", 3: "Midfielder", 4: "Forward"}


class FPLError(Exception):
    """Friendly error raised for unavailable or unexpected FPL responses."""


def fetch_json(path: str, timeout: int = 18) -> dict | list:
    url = f"{BASE_URL}/{path.lstrip('/')}"
    try:
        response = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; FPLTransferIntelligence/1.0)",
                     "Accept": "application/json"},
            timeout=timeout,
        )
        response.raise_for_status()
        return response.json()
    except (requests.exceptions.RequestException, ValueError) as exc:
        raise FPLError(f"FPL request failed ({path}): {exc}") from exc


def load_live_data() -> tuple[dict, list]:
    bootstrap = fetch_json("bootstrap-static/")
    fixtures = fetch_json("fixtures/")
    if not isinstance(bootstrap, dict) or not bootstrap.get("elements") or not isinstance(fixtures, list):
        raise FPLError("FPL returned an unexpected data format.")
    return bootstrap, fixtures


def safe_number(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def next_gameweek(bootstrap: dict) -> int:
    events = sorted(bootstrap.get("events", []), key=lambda e: int(e["id"]))
    for event in events:
        if event.get("is_next"):
            return int(event["id"])
    for event in events:
        if not event.get("finished") and not event.get("is_current"):
            return int(event["id"])
    for event in events:
        if not event.get("finished"):
            return int(event["id"])
    return int(events[-1]["id"]) if events else 1


def latest_public_picks_event(bootstrap: dict) -> int:
    """Latest GW whose squad picks should be public after deadline."""
    events = sorted(bootstrap.get("events", []), key=lambda e: int(e["id"]))
    eligible = [e for e in events if e.get("finished") or e.get("is_current")]
    return int(eligible[-1]["id"]) if eligible else 1


def load_team_picks(manager_id: int, bootstrap: dict) -> tuple[dict, int]:
    target = latest_public_picks_event(bootstrap)
    last_error = ""
    for gw in range(target, max(0, target - 3), -1):
        try:
            data = fetch_json(f"entry/{manager_id}/event/{gw}/picks/")
            if isinstance(data, dict) and data.get("picks"):
                return data, gw
        except FPLError as exc:
            last_error = str(exc)
    raise FPLError(f"Couldn't access public picks for team {manager_id}. {last_error}")


def fixture_list(fixtures: list, club_id: int, start_gw: int, horizon: int) -> list[dict]:
    end_gw = min(38, start_gw + horizon - 1)
    upcoming = []
    for fixture in fixtures:
        gw = fixture.get("event")
        if gw is None or not start_gw <= int(gw) <= end_gw or fixture.get("finished"):
            continue
        if int(fixture.get("team_h", -1)) == club_id:
            upcoming.append({"gw": int(gw), "opponent": int(fixture["team_a"]),
                             "home": True, "difficulty": safe_number(fixture.get("team_h_difficulty"), 3)})
        elif int(fixture.get("team_a", -1)) == club_id:
            upcoming.append({"gw": int(gw), "opponent": int(fixture["team_h"]),
                             "home": False, "difficulty": safe_number(fixture.get("team_a_difficulty"), 3)})
    return sorted(upcoming, key=lambda f: f["gw"])


def player_rating(player: dict, upcoming: list[dict], gw_elapsed: int) -> float:
    """A *relative rating*, not a probability or statistically fitted prediction.

    Weighted recent form/season points per game, fixture difficulty, player
    availability, and playing-time reliability. Return 0 without fixtures.
    """
    if not upcoming:
        return 0.0
    ppg = safe_number(player.get("points_per_game"))
    form = safe_number(player.get("form"))
    baseline = 0.6 * form + 0.4 * ppg
    if baseline <= 0:
        return 0.0
    avg_difficulty = sum(f["difficulty"] for f in upcoming) / len(upcoming)
    fixture_factor = max(0.72, min(1.15, 1.15 - 0.09 * (avg_difficulty - 2)))
    minutes = safe_number(player.get("minutes"))
    reliability = max(0.4, min(1.0, minutes / max(1, gw_elapsed * 65)))
    chance = player.get("chance_of_playing_next_round")
    availability = (safe_number(chance, 100) / 100) if chance is not None else 1.0
    if player.get("status") not in ("a", "d", None):
        availability *= 0.35
    return round(baseline * fixture_factor * reliability * availability * len(upcoming), 2)


def make_player_rows(bootstrap: dict, fixtures: list, horizon: int) -> tuple[list[dict], int]:
    start_gw = next_gameweek(bootstrap)
    elapsed = len([e for e in bootstrap.get("events", []) if e.get("finished")])
    clubs = {int(t["id"]): t["short_name"] for t in bootstrap.get("teams", [])}
    club_names = {int(t["id"]): t["name"] for t in bootstrap.get("teams", [])}
    rows = []
    for p in bootstrap.get("elements", []):
        pid, club = int(p["id"]), int(p["team"])
        up = fixture_list(fixtures, club, start_gw, horizon)
        schedule = ", ".join(f"GW{f['gw']} {clubs.get(f['opponent'], '?')} {'H' if f['home'] else 'A'}"
                             for f in up) or "No fixtures"
        rows.append({
            "id": pid, "Player": p.get("web_name", "?"), "Club": clubs.get(club, "?"),
            "club_id": club, "club_name": club_names.get(club, "?"),
            "Position": POSITION_NAMES.get(p.get("element_type"), "Unknown"),
            "position_id": int(p.get("element_type", 0)),
            "Price (£m)": round(safe_number(p.get("now_cost")) / 10, 1),
            "Form": safe_number(p.get("form")),
            "PPG": safe_number(p.get("points_per_game")),
            "Total points": int(safe_number(p.get("total_points"))),
            "Minutes": int(safe_number(p.get("minutes"))),
            "Availability (%)": int(safe_number(p.get("chance_of_playing_next_round"), 100)),
            "Status": p.get("status", "a"),
            "Fixtures": schedule,
            "Avg FDR": round(sum(f["difficulty"] for f in up) / len(up), 2) if up else None,
            "Fixtures count": len(up),
            "Rating": player_rating(p, up, elapsed),
        })
    return rows, start_gw


def recommend_transfers(rows: list[dict], squad_ids: set[int], bank_m: float,
                        risk: str, max_results: int = 15) -> list[dict]:
    """Find feasible one-for-one changes by position, price and max 3 per club.

    Financial warning: public historical picks do not expose current selling prices.
    Current listed prices are treated as approximations for players being sold.
    """
    by_id = {p["id"]: p for p in rows}
    owned = [by_id[pid] for pid in squad_ids if pid in by_id]
    if not owned:
        return []
    counts = {}
    for p in owned:
        counts[p["club_id"]] = counts.get(p["club_id"], 0) + 1
    min_minutes = {"Safe": 450, "Balanced": 180, "Aggressive": 0}.get(risk, 180)
    min_chance = {"Safe": 75, "Balanced": 50, "Aggressive": 0}.get(risk, 50)
    results = []
    for outgoing in owned:
        for incoming in rows:
            if incoming["id"] in squad_ids or incoming["position_id"] != outgoing["position_id"]:
                continue
            # outgoing's current listed price is NOT the verified selling price
            price_change = round(incoming["Price (£m)"] - outgoing["Price (£m)"], 1)
            if price_change > bank_m + 0.0001:
                continue
            if incoming["club_id"] != outgoing["club_id"] and counts.get(incoming["club_id"], 0) >= 3:
                continue
            if incoming["Minutes"] < min_minutes or incoming["Availability (%)"] < min_chance:
                continue
            if incoming["Status"] not in ("a", "d"):
                continue
            gain = round(incoming["Rating"] - outgoing["Rating"], 2)
            if gain <= 0:
                continue
            results.append({
                "Sell": outgoing["Player"], "Sell club": outgoing["Club"],
                "Buy": incoming["Player"], "Buy club": incoming["Club"],
                "Position": outgoing["Position"],
                "Buy price (£m)": incoming["Price (£m)"],
                "Approx cost change (£m)": price_change,
                "Rating improvement": gain,
                "Sell rating": outgoing["Rating"], "Buy rating": incoming["Rating"],
                "Upcoming fixtures": incoming["Fixtures"],
                "Incoming status": incoming["Status"],
            })
    return sorted(results, key=lambda x: (x["Rating improvement"], -x["Approx cost change (£m)"]), reverse=True)[:max_results]


def validate_squad(rows: list[dict], squad_ids: set[int]) -> list[str]:
    """Check the standard FPL squad shape before using edited picks."""
    issues = []
    if len(squad_ids) != 15:
        issues.append(f"A squad must contain 15 players (selected: {len(squad_ids)}).")
    by_id = {p["id"]: p for p in rows}
    missing = squad_ids - set(by_id)
    if missing:
        issues.append(f"{len(missing)} selected player(s) are missing from the current player dataset.")
    found = [by_id[pid] for pid in squad_ids if pid in by_id]
    required = {1: 2, 2: 5, 3: 5, 4: 3}
    for pos, expected in required.items():
        count = sum(p["position_id"] == pos for p in found)
        if count != expected:
            issues.append(f"{POSITION_NAMES[pos]}: {count} selected; {expected} required.")
    counts = {}
    for p in found:
        counts[p["club_id"]] = counts.get(p["club_id"], 0) + 1
    for club_id, count in counts.items():
        if count > 3:
            issues.append(f"Too many players ({count}) from club {club_id}; maximum is 3.")
    return issues


def prediction_snapshot(recommendations: list[dict], manager_id: int, team_name: str,
                        gameweek: int, horizon: int, risk: str, bank_m: float,
                        squad_source: str, timestamp: str | None = None,
                        squad_ids: set[int] | None = None) -> list[dict]:
    """Export a timestamped record of suggestions, including model/settings provenance.

    Saving a CSV documents the recommendations, not their eventual accuracy.
    """
    timestamp = timestamp or datetime.now(timezone.utc).isoformat(timespec="seconds")
    common = {
        "recorded_at_utc": timestamp, "manager_id": manager_id, "team": team_name,
        "target_start_gw": gameweek, "horizon_gw": horizon, "risk": risk,
        "bank_m": bank_m, "squad_source": squad_source,
        "squad_player_ids": "|".join(str(pid) for pid in sorted(squad_ids or [])),
        "model": "rule_based_v1",
    }
    if not recommendations:
        return [{**common, "rank": 0, "note": "No qualifying positive-rating transfer"}]
    return [{**common, "rank": i, **rec} for i, rec in enumerate(recommendations, 1)]
