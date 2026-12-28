#!/usr/bin/env python3
"""Evaluate and export an ESPN fantasy football league by completed week."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

import requests
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE_URL = "https://lm-api-reads.fantasy.espn.com/apis/v3"
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent / "exports"
DEFAULT_CSV = "espn_fantasy_weekly_export.csv"
DEFAULT_WORKBOOK = "espn_fantasy_weekly_export.xlsx"
DEFAULT_SCHEMA_FILE = "espn_api_schema_snapshot.json"
DATA_DICTIONARY_SHEET = "Data Dictionary"
DATA_DICTIONARY_HEADERS = [
    "Worksheet(s)",
    "Field",
    "Data type",
    "Definition",
    "API source / notes",
]
STAT_FIELD_PATTERN = re.compile(
    r"^(raw_stat|league_points)_(\d+)_(actual|projected|source_\d+)(?:_split_(\d+))?$"
)
VARIANCE_FIELD_PATTERN = re.compile(
    r"^variance_(\d+)_(actual|projected|source_\d+)$"
)
TEAM_DETAIL_FIELD_PATTERN = re.compile(
    r"^(team_tiebreak|team_cumulative)_[a-z0-9_]+$"
)
VIEWS = (
    "mSettings",
    "mTeam",
    "mRoster",
    "mSchedule",
    "mMatchupScore",
    "mBoxscore",
)

CONTEXT_SHEETS = (
    "League Settings",
    "Teams",
    "Schedule",
    "Transactions",
    "NFL Teams",
    "NFL Schedule",
)
CONTEXT_FIELD_DEFINITIONS: dict[str, list[tuple[str, str, str, str]]] = {
    "League Settings": [
        ("setting", "Text", "League setting or export metadata name.", "Derived from ESPN settings/status."),
        ("value", "Text or number", "Current value of the setting.", "ESPN mSettings and status views; refreshed every run."),
        ("description", "Text", "Plain-language meaning of the setting.", "Exporter description."),
    ],
    "Teams": [
        ("team_id", "Integer", "ESPN fantasy team identifier.", "teams[].id."),
        ("team_name", "Text", "Current fantasy team name.", "teams[].location + nickname, or name."),
        ("team_abbreviation", "Text", "Current fantasy team abbreviation.", "teams[].abbrev."),
        ("manager_first_names", "Text", "First names of team managers; no IDs or last names are exported.", "teams[].owners matched to members[].firstName."),
        ("division_name", "Text", "League division name.", "teams[].divisionId matched to scheduleSettings.divisions."),
        ("wins", "Integer", "Season-to-date head-to-head wins.", "teams[].record.overall.wins."),
        ("losses", "Integer", "Season-to-date head-to-head losses.", "teams[].record.overall.losses."),
        ("ties", "Integer", "Season-to-date head-to-head ties.", "teams[].record.overall.ties."),
        ("win_percentage", "Number", "Season-to-date winning percentage (0 to 1).", "teams[].record.overall.percentage."),
        ("points_for", "Number", "Season-to-date fantasy points scored.", "teams[].record.overall.pointsFor."),
        ("points_against", "Number", "Season-to-date fantasy points allowed.", "teams[].record.overall.pointsAgainst."),
        ("games_back", "Number", "Games behind the league leader.", "teams[].record.overall.gamesBack."),
        ("streak_type", "Text", "Current streak type (WIN, LOSS, or TIE).", "teams[].record.overall.streakType."),
        ("streak_length", "Integer", "Current streak length.", "teams[].record.overall.streakLength."),
        ("playoff_seed", "Integer", "ESPN's current playoff seed or standings position.", "teams[].playoffSeed."),
        ("current_projected_rank", "Integer", "ESPN's projected final rank, if provided.", "teams[].currentProjectedRank."),
        ("waiver_rank", "Integer", "Current waiver priority; lower is better.", "teams[].waiverRank."),
        ("acquisitions", "Integer", "Season-to-date player additions.", "teams[].transactionCounter.acquisitions."),
        ("drops", "Integer", "Season-to-date player drops.", "teams[].transactionCounter.drops."),
        ("trades", "Integer", "Season-to-date trades.", "teams[].transactionCounter.trades."),
        ("move_to_ir", "Integer", "Season-to-date moves to injured reserve.", "teams[].transactionCounter.moveToIR."),
        ("move_to_active", "Integer", "Season-to-date lineup moves into active slots.", "teams[].transactionCounter.moveToActive."),
    ],
    "Schedule": [
        ("matchup_period_id", "Integer", "Fantasy matchup period.", "schedule[].matchupPeriodId."),
        ("scoring_weeks", "Text", "NFL scoring week or weeks in the matchup period.", "settings.scheduleSettings.matchupPeriods."),
        ("season_phase", "Text", "Regular season or playoffs.", "Matchup period compared with scheduleSettings.matchupPeriodCount."),
        ("matchup_id", "Integer", "ESPN matchup identifier.", "schedule[].id."),
        ("game_status", "Text", "Final, In progress, or Upcoming when the workbook was refreshed.", "Matchup weeks compared with ESPN current scoring period."),
        ("playoff_tier_type", "Text", "ESPN bracket tier, such as NONE or WINNERS_BRACKET.", "schedule[].playoffTierType."),
        ("home_team_id", "Integer", "Home fantasy team identifier.", "schedule[].home.teamId."),
        ("home_team_name", "Text", "Home fantasy team name.", "Team lookup."),
        ("home_manager_first_names", "Text", "Home team manager first names.", "Teams worksheet."),
        ("home_points", "Number", "Home points; partial if in progress, blank if upcoming.", "schedule[].home.totalPoints."),
        ("away_team_id", "Integer", "Away fantasy team identifier; blank for a bye.", "schedule[].away.teamId."),
        ("away_team_name", "Text", "Away fantasy team name.", "Team lookup."),
        ("away_manager_first_names", "Text", "Away team manager first names.", "Teams worksheet."),
        ("away_points", "Number", "Away points; partial if in progress, blank if upcoming.", "schedule[].away.totalPoints."),
        ("winner_team_name", "Text", "Winning team, TIE, or blank if undecided.", "schedule[].winner mapped to team."),
        ("point_margin", "Number", "Absolute point difference for final matchups.", "Derived from home_points and away_points."),
    ],
    "Transactions": [
        ("transaction_id", "Text", "ESPN transaction identifier; one transaction can contain several player moves.", "transactions[].id."),
        ("scoring_week", "Integer", "Scoring week associated with the transaction.", "transactions[].scoringPeriodId."),
        ("processed_local", "Text", "Local date and time ESPN processed the transaction.", "transactions[].processDate (epoch milliseconds)."),
        ("transaction_type", "Text", "WAIVER, FREEAGENT, TRADE_ACCEPT, or another ESPN type.", "transactions[].type."),
        ("team_id", "Integer", "Fantasy team that initiated the transaction.", "transactions[].teamId."),
        ("team_name", "Text", "Initiating fantasy team name.", "Team lookup."),
        ("action", "Text", "DRAFT, ADD, DROP, TRADE, or another non-lineup player move.", "transactions[].items[].type; LINEUP moves are excluded."),
        ("player_id", "Integer", "ESPN player identifier; join to player_id on Week N sheets.", "transactions[].items[].playerId."),
        ("player_name", "Text", "Player name.", "League kona_player_info lookup."),
        ("player_position", "Text", "Player's default position.", "kona_player_info player.defaultPositionId."),
        ("player_nfl_team", "Text", "Player's current NFL team abbreviation.", "player.proTeamId matched to NFL Teams."),
        ("from_team_name", "Text", "Team losing the player, or Free agency/Waivers.", "transactions[].items[].fromTeamId."),
        ("to_team_name", "Text", "Team receiving the player, or Free agency/Waivers.", "transactions[].items[].toTeamId."),
        ("bid_amount", "Number", "FAAB bid, if the league uses a budget.", "transactions[].bidAmount."),
    ],
    "NFL Teams": [
        ("pro_team_id", "Integer", "ESPN NFL team identifier; join to player_pro_team_id on Week N sheets.", "settings.proTeams[].id."),
        ("abbreviation", "Text", "NFL team abbreviation.", "settings.proTeams[].abbrev."),
        ("team_name", "Text", "NFL team location and name.", "settings.proTeams[].location + name."),
        ("bye_week", "Integer", "NFL bye week.", "settings.proTeams[].byeWeek."),
    ],
    "NFL Schedule": [
        ("scoring_week", "Integer", "NFL scoring week.", "proGamesByScoringPeriod key."),
        ("game_id", "Integer", "ESPN NFL game identifier.", "proGamesByScoringPeriod[].id."),
        ("kickoff_local", "Text", "Local kickoff date and time.", "proGamesByScoringPeriod[].date (epoch milliseconds)."),
        ("away_team", "Text", "Away NFL team abbreviation.", "awayProTeamId matched to NFL Teams."),
        ("home_team", "Text", "Home NFL team abbreviation.", "homeProTeamId matched to NFL Teams."),
        ("stats_official", "Boolean", "Whether ESPN marks the game's statistics official.", "proGamesByScoringPeriod[].statsOfficial."),
    ],
}

POSITION_NAMES = {
    0: "Unknown",
    1: "QB",
    2: "RB",
    3: "WR",
    4: "TE",
    5: "K",
    16: "D/ST",
}

LINEUP_SLOT_NAMES = {
    0: "QB",
    1: "TQB",
    2: "RB",
    3: "RB/WR",
    4: "WR",
    5: "WR/TE",
    6: "TE",
    7: "OP",
    8: "DT",
    9: "DE",
    10: "LB",
    11: "DL",
    12: "CB",
    13: "S",
    14: "DB",
    15: "DP",
    16: "D/ST",
    17: "K",
    18: "P",
    19: "HC",
    20: "Bench",
    21: "IR",
    22: "Unknown",
    23: "FLEX",
    24: "EDR",
}
NON_STARTER_SLOTS = {20, 21}
STAT_SOURCE_NAMES = {0: "actual", 1: "projected"}

HEADERS = [
    "league_id",
    "season_id",
    "week_number",
    "matchup_id",
    "matchup_period_id",
    "playoff_tier_type",
    "elimination_matchup_period",
    "team_id",
    "team_name",
    "team_abbreviation",
    "home_away",
    "opponent_team_id",
    "opponent_team_name",
    "matchup_winner",
    "team_points",
    "team_projected_points",
    "team_matchup_points",
    "team_cumulative_wins",
    "team_cumulative_losses",
    "team_cumulative_ties",
    "team_adjustment",
    "team_tiebreak_wins",
    "team_tiebreak_losses",
    "team_tiebreak_ties",
    "opponent_points",
    "opponent_projected_points",
    "player_id",
    "player_name",
    "player_first_name",
    "player_last_name",
    "roster_team_id",
    "player_pool_status",
    "player_position",
    "player_pro_team_id",
    "player_jersey",
    "player_universe_id",
    "player_active",
    "player_injured",
    "player_injury_status",
    "player_eligible_lineup_slots",
    "roster_entry_status",
    "roster_injury_status",
    "lineup_slot_id",
    "lineup_slot",
    "is_starter",
    "actual_points",
    "projected_points",
    "actual_points_ceiling",
    "projected_points_ceiling",
]

FIELD_DEFINITIONS = {
    "league_id": ("Integer", "ESPN identifier for this fantasy league.", "League endpoint path."),
    "season_id": ("Integer", "ESPN season year.", "League endpoint path."),
    "week_number": ("Integer", "NFL scoring period represented by this row; preseason period 0 is excluded.", "Request scoringPeriodId."),
    "matchup_id": ("Integer", "ESPN identifier for the scheduled matchup.", "schedule[].id."),
    "matchup_period_id": ("Integer", "ESPN matchup period. A matchup period can span multiple scoring weeks.", "schedule[].matchupPeriodId."),
    "playoff_tier_type": ("Text", "ESPN playoff tier label for this matchup, if provided.", "schedule[].playoffTierType."),
    "elimination_matchup_period": ("Integer", "ESPN elimination matchup-period value for this team, if provided.", "Matchup-side eliminationMatchupPeriod."),
    "team_id": ("Integer", "ESPN fantasy team identifier.", "Matchup-side teamId."),
    "team_name": ("Text", "Fantasy team name assembled from ESPN location/nickname or name.", "League teams[].location, nickname, and name."),
    "team_abbreviation": ("Text", "ESPN team abbreviation.", "League teams[].abbrev."),
    "home_away": ("Text", "This team's side in the matchup: home or away.", "schedule[].home / schedule[].away."),
    "opponent_team_id": ("Integer", "Opponent's ESPN fantasy team identifier.", "Opposing matchup-side teamId."),
    "opponent_team_name": ("Text", "Opponent's fantasy team name.", "League teams lookup by opponent_team_id."),
    "matchup_winner": ("Text", "ESPN matchup winner marker (for example HOME, AWAY, or UNDECIDED).", "schedule[].winner."),
    "team_points": ("Number", "This team's actual points for this scoring week.", "Matchup-side pointsByScoringPeriod[week], falling back to totalPoints."),
    "team_projected_points": ("Number", "ESPN projected points for this matchup side.", "Matchup-side totalProjectedPoints."),
    "team_matchup_points": ("Number", "ESPN total points for the matchup side; in a multi-week matchup this may cover more than one scoring week.", "Matchup-side totalPoints."),
    "team_cumulative_wins": ("Integer", "Wins in ESPN's cumulative-score summary, if present.", "Matchup-side cumulativeScore.wins."),
    "team_cumulative_losses": ("Integer", "Losses in ESPN's cumulative-score summary, if present.", "Matchup-side cumulativeScore.losses."),
    "team_cumulative_ties": ("Integer", "Ties in ESPN's cumulative-score summary, if present.", "Matchup-side cumulativeScore.ties."),
    "team_adjustment": ("Number", "ESPN score adjustment for this team in this matchup.", "Matchup-side adjustment."),
    "team_tiebreak_wins": ("Integer", "Wins in ESPN's team-level matchup tiebreak data, if present.", "Matchup-side tiebreak.wins."),
    "team_tiebreak_losses": ("Integer", "Losses in ESPN's team-level matchup tiebreak data, if present.", "Matchup-side tiebreak.losses."),
    "team_tiebreak_ties": ("Integer", "Ties in ESPN's team-level matchup tiebreak data, if present.", "Matchup-side tiebreak.ties."),
    "opponent_points": ("Number", "Opponent's actual points for this scoring week.", "Opponent pointsByScoringPeriod[week], falling back to totalPoints."),
    "opponent_projected_points": ("Number", "ESPN projected points for the opposing matchup side.", "Opponent totalProjectedPoints."),
    "player_id": ("Integer", "ESPN player identifier.", "Roster entry playerPoolEntry.player.id."),
    "player_name": ("Text", "Player's full name as returned by ESPN.", "Roster entry playerPoolEntry.player.fullName."),
    "player_first_name": ("Text", "Player's first name.", "Roster entry playerPoolEntry.player.firstName."),
    "player_last_name": ("Text", "Player's last name.", "Roster entry playerPoolEntry.player.lastName."),
    "roster_team_id": ("Integer", "ESPN team identifier associated with this player-pool entry.", "Roster entry playerPoolEntry.onTeamId."),
    "player_pool_status": ("Text", "ESPN status for the player-pool entry.", "Roster entry playerPoolEntry.status."),
    "player_position": ("Text or integer", "Player's default fantasy position.", "Roster entry playerPoolEntry.player.defaultPositionId."),
    "player_pro_team_id": ("Integer", "ESPN identifier for the player's NFL team.", "Roster entry playerPoolEntry.player.proTeamId."),
    "player_jersey": ("Text or integer", "NFL jersey number, if provided.", "Roster entry playerPoolEntry.player.jersey."),
    "player_universe_id": ("Integer", "ESPN player-universe identifier, if provided.", "Roster entry playerPoolEntry.player.universeId."),
    "player_active": ("Boolean", "ESPN active flag for this player.", "Roster entry playerPoolEntry.player.active."),
    "player_injured": ("Boolean", "ESPN injured flag for this player.", "Roster entry playerPoolEntry.player.injured."),
    "player_injury_status": ("Text", "ESPN injury-status label for this player.", "Roster entry playerPoolEntry.player.injuryStatus."),
    "player_eligible_lineup_slots": ("Text", "Semicolon-separated lineup slots for which ESPN marks the player eligible.", "Roster entry playerPoolEntry.player.eligibleSlots; slot IDs mapped where known."),
    "roster_entry_status": ("Text or integer", "ESPN status for this team roster entry.", "Matchup-side roster entry status."),
    "roster_injury_status": ("Text", "ESPN injury-status label on this roster entry.", "Matchup-side roster entry injuryStatus."),
    "lineup_slot_id": ("Integer", "ESPN lineup slot assigned to this player for the scoring week.", "Roster entry lineupSlotId."),
    "lineup_slot": ("Text", "Readable lineup slot name.", "lineup_slot_id mapped using the ESPN slot ID table in this exporter."),
    "is_starter": ("Boolean", "False for bench or injured-reserve slots; true for other assigned lineup slots.", "Derived from lineup_slot_id."),
    "actual_points": ("Number", "ESPN-applied fantasy points for this player in the scoring week.", "Roster entry applied total or player stats record with statSourceId 0."),
    "projected_points": ("Number", "ESPN-projected fantasy points for this player in the scoring week.", "Player stats record with statSourceId 1."),
    "actual_points_ceiling": ("Number", "ESPN's actual-record point ceiling, if provided.", "Player stats record appliedTotalCeiling with statSourceId 0."),
    "projected_points_ceiling": ("Number", "ESPN's projected point ceiling, if provided.", "Player stats record appliedTotalCeiling with statSourceId 1."),
}


class ExportError(RuntimeError):
    """A user-actionable export failure."""


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    script_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(
        description=(
            "Evaluate ESPN's current private-league payload and export completed "
            "weeks to CSV and an Excel workbook."
        )
    )
    parser.add_argument(
        "--output-dir",
        help="Output folder. Defaults to ESPN_OUTPUT_DIR, then ./exports next to the script.",
    )
    parser.add_argument("--output-file", default=DEFAULT_CSV)
    parser.add_argument("--workbook-file", default=DEFAULT_WORKBOOK)
    parser.add_argument("--schema-file", default=DEFAULT_SCHEMA_FILE)
    parser.add_argument("--env-file", default=str(script_dir / ".env"))
    parser.add_argument("--week-start", type=int, default=1)
    parser.add_argument("--week-end", type=int)
    parser.add_argument(
        "--include-current",
        action="store_true",
        help="Permit an in-progress current-week snapshot (not recommended for weekly final data).",
    )
    parser.add_argument(
        "--force-refresh",
        action="store_true",
        help="Replace the selected weeks in both outputs instead of skipping existing weeks.",
    )
    parser.add_argument(
        "--probe-only",
        action="store_true",
        help="Authenticate, evaluate the current API schema, and write no data exports.",
    )
    return parser.parse_args(argv)


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line_number, raw_line in enumerate(
        path.read_text(encoding="utf-8-sig").splitlines(), start=1
    ):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ExportError(f"Invalid .env entry at {path}:{line_number}")
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def require_env(names: Iterable[str]) -> dict[str, str]:
    values: dict[str, str] = {}
    missing: list[str] = []
    for name in names:
        value = os.getenv(name, "").strip()
        if value:
            values[name] = value
        else:
            missing.append(name)
    if missing:
        raise ExportError(
            "Missing required environment variables: " + ", ".join(missing)
        )
    return values


def make_session(env: Mapping[str, str]) -> requests.Session:
    retry = Retry(
        total=4,
        connect=4,
        read=4,
        status=4,
        backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset({"GET"}),
        respect_retry_after_header=True,
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.headers.update(
        {
            "User-Agent": env.get(
                "ESPN_USER_AGENT",
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/126.0 Safari/537.36",
            ),
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "Origin": "https://fantasy.espn.com",
            "Referer": "https://fantasy.espn.com/",
        }
    )
    session.cookies.set("espn_s2", env["ESPN_ESPN_S2"], domain=".espn.com")
    session.cookies.set("SWID", env["ESPN_SWID"], domain=".espn.com")
    return session


def league_url(env: Mapping[str, str]) -> str:
    return (
        f"{BASE_URL}/games/{env['ESPN_GAME_CODE']}/seasons/"
        f"{env['ESPN_SEASON_ID']}/segments/0/leagues/{env['ESPN_LEAGUE_ID']}"
    )


def request_json(
    session: requests.Session,
    url: str,
    params: Optional[Sequence[tuple[str, Any]]] = None,
) -> dict[str, Any]:
    try:
        response = session.get(url, params=params, timeout=(10, 45))
    except requests.RequestException as exc:
        raise ExportError(f"ESPN request failed: {exc}") from exc

    if response.status_code in (401, 403):
        raise ExportError(
            f"ESPN authentication failed (HTTP {response.status_code}). "
            "Refresh ESPN_ESPN_S2 and ESPN_SWID in the local .env file."
        )
    if response.status_code >= 400:
        raise ExportError(
            f"ESPN returned HTTP {response.status_code}: {response.text[:300]}"
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise ExportError(
            "ESPN did not return JSON; the endpoint or authentication contract may have changed."
        ) from exc
    if not isinstance(payload, dict):
        raise ExportError("ESPN returned an unexpected non-object JSON payload.")
    if payload.get("messages"):
        messages = "; ".join(str(item) for item in payload["messages"])
        raise ExportError(f"ESPN rejected the request: {messages}")
    return payload


def repeated_view_params(
    views: Iterable[str], scoring_period: Optional[int] = None
) -> list[tuple[str, Any]]:
    params: list[tuple[str, Any]] = [("view", view) for view in views]
    if scoring_period is not None:
        params.append(("scoringPeriodId", scoring_period))
    return params


def first_not_none(*values: Any, default: Any = "") -> Any:
    for value in values:
        if value is not None:
            return value
    return default


def team_name(team: Mapping[str, Any]) -> str:
    location = str(team.get("location") or "").strip()
    nickname = str(team.get("nickname") or "").strip()
    if location or nickname:
        return f"{location} {nickname}".strip()
    return str(team.get("name") or f"Team {team.get('id', 'unknown')}").strip()


def build_team_lookup(payload: Mapping[str, Any]) -> dict[int, dict[str, Any]]:
    lookup: dict[int, dict[str, Any]] = {}
    for team in payload.get("teams") or []:
        if not isinstance(team, dict) or not isinstance(team.get("id"), int):
            continue
        lookup[team["id"]] = {
            "name": team_name(team),
            "abbreviation": team.get("abbrev") or "",
        }
    return lookup


def shape_paths(value: Any, path: str = "$") -> dict[str, list[str]]:
    observed: defaultdict[str, set[str]] = defaultdict(set)

    def visit(item: Any, item_path: str) -> None:
        observed[item_path].add(type(item).__name__)
        if isinstance(item, dict):
            for key, child in item.items():
                visit(child, f"{item_path}.{key}")
        elif isinstance(item, list):
            for child in item[:25]:
                visit(child, f"{item_path}[]")

    visit(value, path)
    return {key: sorted(types) for key, types in sorted(observed.items())}


def path_exists(payload: Mapping[str, Any], path: Sequence[str]) -> bool:
    candidates: list[Any] = [payload]
    for part in path:
        next_candidates: list[Any] = []
        for candidate in candidates:
            if isinstance(candidate, dict) and part in candidate:
                child = candidate[part]
                next_candidates.extend(child if isinstance(child, list) else [child])
        candidates = next_candidates
        if not candidates:
            return False
    return True


def write_schema_snapshot(
    path: Path, payload: Mapping[str, Any], endpoint: str
) -> None:
    availability = {
        "league_settings": path_exists(payload, ("settings",)),
        "schedule_settings": path_exists(payload, ("settings", "scheduleSettings")),
        "roster_settings": path_exists(payload, ("settings", "rosterSettings")),
        "teams": path_exists(payload, ("teams",)),
        "team_rosters": path_exists(payload, ("teams", "roster", "entries")),
        "schedule": path_exists(payload, ("schedule",)),
        "members": path_exists(payload, ("members",)),
        "status": path_exists(payload, ("status",)),
    }
    snapshot = {
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "endpoint": endpoint,
        "requested_views": list(VIEWS),
        "root_keys": sorted(payload.keys()),
        "availability": availability,
        "schema_paths_and_types": shape_paths(payload),
        "note": "Values are intentionally omitted; this file records shape and availability only.",
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(snapshot, indent=2, sort_keys=True), encoding="utf-8"
    )
    temporary.replace(path)


def scoring_weeks(payload: Mapping[str, Any]) -> list[int]:
    weeks: set[int] = set()
    schedule_settings = (payload.get("settings") or {}).get("scheduleSettings") or {}
    matchup_periods = schedule_settings.get("matchupPeriods") or {}
    if isinstance(matchup_periods, dict):
        for period_weeks in matchup_periods.values():
            if isinstance(period_weeks, list):
                weeks.update(
                    week for week in period_weeks if isinstance(week, int) and week >= 1
                )
    if not weeks:
        for matchup in payload.get("schedule") or []:
            if not isinstance(matchup, dict):
                continue
            week = matchup.get("matchupPeriodId")
            if isinstance(week, int) and week >= 1:
                weeks.add(week)
    return sorted(weeks)


def current_scoring_period(payload: Mapping[str, Any]) -> Optional[int]:
    status = payload.get("status") or {}
    for value in (
        payload.get("scoringPeriodId"),
        status.get("currentScoringPeriod"),
        status.get("latestScoringPeriod"),
    ):
        if isinstance(value, int):
            return value
    return None


def completed_week_cutoff(
    payload: Mapping[str, Any], include_current: bool = False
) -> int:
    current = current_scoring_period(payload)
    if current is None:
        raise ExportError(
            "The payload has no current scoring-period metadata. Refusing to infer "
            "completed weeks from the future-filled schedule."
        )
    if current < 1:
        return 0
    if include_current:
        return current
    status = payload.get("status") or {}
    if status.get("isActive") is False:
        latest = status.get("latestScoringPeriod")
        if isinstance(latest, int):
            return latest
    return current - 1


def determine_weeks(
    payload: Mapping[str, Any],
    start_week: int,
    end_week: Optional[int],
    include_current: bool,
) -> list[int]:
    if start_week < 1:
        raise ExportError("--week-start must be 1 or greater; preseason week 0 is excluded.")
    available = scoring_weeks(payload)
    if not available:
        raise ExportError("No regular-season scoring weeks were found in the API payload.")
    cutoff = completed_week_cutoff(payload, include_current)
    requested_end = cutoff if end_week is None else end_week
    if requested_end > cutoff:
        qualifier = "current" if include_current else "completed"
        raise ExportError(
            f"Week {requested_end} is beyond the latest {qualifier} scoring period "
            f"({cutoff}). No future week will be exported."
        )
    if requested_end < start_week:
        return []
    return [
        week
        for week in available
        if start_week <= week <= requested_end and week >= 1
    ]


def matchup_period_for_week(payload: Mapping[str, Any], week: int) -> Optional[int]:
    schedule_settings = (payload.get("settings") or {}).get("scheduleSettings") or {}
    matchup_periods = schedule_settings.get("matchupPeriods") or {}
    if isinstance(matchup_periods, dict):
        for period, weeks in matchup_periods.items():
            if isinstance(weeks, list) and week in weeks:
                try:
                    return int(period)
                except (TypeError, ValueError):
                    return None
    return week


def roster_entries(side: Mapping[str, Any]) -> list[dict[str, Any]]:
    for key in (
        "rosterForCurrentScoringPeriod",
        "rosterForCurrentMatchupPeriod",
        "rosterForMatchupPeriod",
        "roster",
    ):
        roster = side.get(key)
        if isinstance(roster, dict) and isinstance(roster.get("entries"), list):
            return [entry for entry in roster["entries"] if isinstance(entry, dict)]
    return []


def points_from_stats(
    player: Mapping[str, Any], week: int, source_id: int
) -> Any:
    candidates: list[Mapping[str, Any]] = []
    for stat in player.get("stats") or []:
        if not isinstance(stat, dict):
            continue
        if stat.get("scoringPeriodId") == week and stat.get("statSourceId") == source_id:
            candidates.append(stat)
    if not candidates:
        return ""
    selected = next(
        (stat for stat in candidates if stat.get("statSplitTypeId") == 1),
        candidates[0],
    )
    return first_not_none(
        selected.get("appliedTotal"), selected.get("points"), default=""
    )


def player_stat_fields(player: Mapping[str, Any], week: int) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for stat in player.get("stats") or []:
        if not isinstance(stat, dict) or stat.get("scoringPeriodId") != week:
            continue
        source_id = stat.get("statSourceId")
        source = STAT_SOURCE_NAMES.get(
            source_id,
            f"source_{source_id}" if source_id is not None else "source_unknown",
        )
        split_id = stat.get("statSplitTypeId", 1)
        split_suffix = f"_split_{split_id}" if split_id != 1 else ""
        for source_key, prefix in (
            ("stats", "raw_stat"),
            ("appliedStats", "league_points"),
        ):
            values = stat.get(source_key) or {}
            if not isinstance(values, dict):
                raise ExportError(
                    f"ESPN returned a non-object player stat map ({source_key})."
                )
            for stat_id, value in values.items():
                try:
                    normalized_id = str(int(stat_id))
                except (TypeError, ValueError) as exc:
                    raise ExportError(
                        f"ESPN returned an unsupported statistic ID in {source_key}."
                    ) from exc
                field = (
                    f"{prefix}_{normalized_id}_{source}{split_suffix}"
                )
                if field in fields and fields[field] != value:
                    raise ExportError(
                        "ESPN returned conflicting values for one player-stat "
                        f"column ({field})."
                    )
                fields[field] = value
        if source in {"actual", "projected"}:
            ceiling = stat.get("appliedTotalCeiling")
            if ceiling is not None:
                fields[f"{source}_points_ceiling"] = ceiling
        variance = stat.get("variance") or {}
        if not isinstance(variance, dict):
            raise ExportError("ESPN returned a non-object player variance map.")
        for stat_id, value in variance.items():
            try:
                normalized_id = str(int(stat_id))
            except (TypeError, ValueError) as exc:
                raise ExportError(
                    "ESPN returned an unsupported statistic ID in variance."
                ) from exc
            fields[f"variance_{normalized_id}_{source}"] = value
    return fields


def stat_field_sort_key(field: str) -> tuple[Any, ...]:
    match = STAT_FIELD_PATTERN.fullmatch(field)
    if match:
        prefix, stat_id, source, split_id = match.groups()
        prefix_order = 0 if prefix == "raw_stat" else 1
        source_order = {"actual": 0, "projected": 1}.get(source, 2)
        return (
            prefix_order,
            int(stat_id),
            source_order,
            int(source.removeprefix("source_"))
            if source.startswith("source_")
            else 0,
            int(split_id) if split_id is not None else 1,
        )
    variance = VARIANCE_FIELD_PATTERN.fullmatch(field)
    if variance:
        stat_id, source = variance.groups()
        source_order = {"actual": 0, "projected": 1}.get(source, 2)
        return (2, int(stat_id), source_order, source)
    if TEAM_DETAIL_FIELD_PATTERN.fullmatch(field):
        return (3, field)
    return (4, field)


def dynamic_stat_headers(rows: Iterable[Mapping[str, Any]]) -> list[str]:
    return sorted(
        {
            field
            for row in rows
            for field in row
            if field not in HEADERS
            and (
                STAT_FIELD_PATTERN.fullmatch(str(field))
                or VARIANCE_FIELD_PATTERN.fullmatch(str(field))
                or TEAM_DETAIL_FIELD_PATTERN.fullmatch(str(field))
            )
        },
        key=stat_field_sort_key,
    )


def flatten_team_score_details(value: Any, prefix: str) -> dict[str, Any]:
    fields: dict[str, Any] = {}

    def visit(current: Any, field: str) -> None:
        if isinstance(current, dict):
            for key, child in current.items():
                part = re.sub(r"(?<!^)(?=[A-Z])", "_", str(key))
                part = re.sub(r"[^A-Za-z0-9]+", "_", part).strip("_").lower()
                if part:
                    visit(child, f"{field}_{part}")
        elif isinstance(current, list):
            for index, child in enumerate(current):
                visit(child, f"{field}_{index}")
        else:
            if TEAM_DETAIL_FIELD_PATTERN.fullmatch(field):
                fields[field] = current

    if isinstance(value, dict):
        for key, child in value.items():
            if key in {"wins", "losses", "ties"} or child is None:
                continue
            part = re.sub(r"(?<!^)(?=[A-Z])", "_", str(key))
            part = re.sub(r"[^A-Za-z0-9]+", "_", part).strip("_").lower()
            if part:
                visit(child, f"{prefix}_{part}")
    return fields


def tiebreak_details(side: Mapping[str, Any]) -> dict[str, Any]:
    tiebreak = side.get("tiebreak")
    if not isinstance(tiebreak, dict):
        return {}
    details = {
        "team_tiebreak_wins": first_not_none(tiebreak.get("wins")),
        "team_tiebreak_losses": first_not_none(tiebreak.get("losses")),
        "team_tiebreak_ties": first_not_none(tiebreak.get("ties")),
    }
    details.update(flatten_team_score_details(tiebreak, "team_tiebreak"))
    return details


def cumulative_score_details(side: Mapping[str, Any]) -> dict[str, Any]:
    cumulative = side.get("cumulativeScore")
    if not isinstance(cumulative, dict):
        return {}
    details = {
        "team_cumulative_wins": first_not_none(cumulative.get("wins")),
        "team_cumulative_losses": first_not_none(cumulative.get("losses")),
        "team_cumulative_ties": first_not_none(cumulative.get("ties")),
    }
    details.update(
        flatten_team_score_details(cumulative, "team_cumulative")
    )
    return details


def player_details(entry: Mapping[str, Any], week: int) -> dict[str, Any]:
    pool_entry = entry.get("playerPoolEntry") or {}
    if not isinstance(pool_entry, dict):
        pool_entry = {}
    player = pool_entry.get("player") or entry.get("player") or {}
    if not isinstance(player, dict):
        player = {}
    slot_id = entry.get("lineupSlotId")
    position_id = player.get("defaultPositionId")
    eligible_slots = player.get("eligibleSlots") or []
    if not isinstance(eligible_slots, list):
        eligible_slots = []
    details = {
        "player_id": first_not_none(player.get("id"), pool_entry.get("id")),
        "player_name": player.get("fullName") or "",
        "player_first_name": player.get("firstName") or "",
        "player_last_name": player.get("lastName") or "",
        "roster_team_id": first_not_none(pool_entry.get("onTeamId")),
        "player_pool_status": pool_entry.get("status") or "",
        "player_position": POSITION_NAMES.get(position_id, position_id or ""),
        "player_pro_team_id": first_not_none(player.get("proTeamId")),
        "player_jersey": first_not_none(player.get("jersey")),
        "player_universe_id": first_not_none(player.get("universeId")),
        "player_active": first_not_none(player.get("active")),
        "player_injured": first_not_none(player.get("injured")),
        "player_injury_status": first_not_none(player.get("injuryStatus")),
        "player_eligible_lineup_slots": "; ".join(
            str(LINEUP_SLOT_NAMES.get(slot, slot)) for slot in eligible_slots
        ),
        "roster_entry_status": first_not_none(entry.get("status")),
        "roster_injury_status": first_not_none(entry.get("injuryStatus")),
        "lineup_slot_id": first_not_none(slot_id),
        "lineup_slot": LINEUP_SLOT_NAMES.get(slot_id, slot_id or ""),
        "is_starter": slot_id not in NON_STARTER_SLOTS if slot_id is not None else "",
        "actual_points": first_not_none(
            entry.get("appliedStatTotal"),
            pool_entry.get("appliedStatTotal"),
            points_from_stats(player, week, 0),
        ),
        "projected_points": first_not_none(
            entry.get("projectedStatTotal"),
            pool_entry.get("projectedStatTotal"),
            points_from_stats(player, week, 1),
        ),
    }
    details.update(player_stat_fields(player, week))
    return details


def flatten_week(
    payload: Mapping[str, Any],
    env: Mapping[str, str],
    week: int,
    matchup_period_id: Optional[int],
    teams: Mapping[int, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    schedule = payload.get("schedule") or []
    relevant = [
        matchup
        for matchup in schedule
        if isinstance(matchup, dict)
        and (
            matchup_period_id is None
            or matchup.get("matchupPeriodId") == matchup_period_id
        )
    ]
    for matchup in relevant:
        matchup_id = first_not_none(matchup.get("id"))
        winner = matchup.get("winner") or ""
        home = matchup.get("home") or {}
        away = matchup.get("away") or {}
        if not isinstance(home, dict) or not isinstance(away, dict):
            continue
        for side_name, side, opponent in (
            ("home", home, away),
            ("away", away, home),
        ):
            team_id = side.get("teamId")
            opponent_id = opponent.get("teamId")
            if not isinstance(team_id, int):
                continue
            team = teams.get(team_id, {})
            opponent_team = teams.get(opponent_id, {})
            side_rows = roster_entries(side)
            if not side_rows:
                continue
            for entry in side_rows:
                details = player_details(entry, week)
                rows.append(
                    {
                        "league_id": env["ESPN_LEAGUE_ID"],
                        "season_id": env["ESPN_SEASON_ID"],
                        "week_number": week,
                        "matchup_id": matchup_id,
                        "matchup_period_id": first_not_none(
                            matchup.get("matchupPeriodId"), matchup_period_id
                        ),
                        "playoff_tier_type": first_not_none(
                            matchup.get("playoffTierType")
                        ),
                        "elimination_matchup_period": first_not_none(
                            side.get("eliminationMatchupPeriod")
                        ),
                        "team_id": team_id,
                        "team_name": team.get("name", f"Team {team_id}"),
                        "team_abbreviation": team.get("abbreviation", ""),
                        "home_away": side_name,
                        "opponent_team_id": first_not_none(opponent_id),
                        "opponent_team_name": opponent_team.get("name", ""),
                        "matchup_winner": winner,
                        "team_points": first_not_none(
                            (side.get("pointsByScoringPeriod") or {}).get(str(week)),
                            side.get("totalPoints"),
                        ),
                        "team_projected_points": first_not_none(
                            side.get("totalProjectedPoints")
                        ),
                        "team_matchup_points": first_not_none(
                            side.get("totalPoints")
                        ),
                        "team_adjustment": first_not_none(side.get("adjustment")),
                        "opponent_points": first_not_none(
                            (opponent.get("pointsByScoringPeriod") or {}).get(
                                str(week)
                            ),
                            opponent.get("totalPoints"),
                        ),
                        "opponent_projected_points": first_not_none(
                            opponent.get("totalProjectedPoints")
                        ),
                        **tiebreak_details(side),
                        **cumulative_score_details(side),
                        **details,
                    }
                )
    if not rows:
        raise ExportError(
            f"Week {week} returned no player-level boxscore rows. The ESPN schema "
            "or requested views may have changed; no empty placeholder will be saved."
        )
    return rows


def fetch_week(
    session: requests.Session,
    env: Mapping[str, str],
    week: int,
    matchup_period_id: Optional[int],
    teams: Mapping[int, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    payload = request_json(
        session,
        league_url(env),
        repeated_view_params(
            ("mBoxscore", "mMatchupScore", "mScoreboard", "mRoster"), week
        ),
    )
    return flatten_week(payload, env, week, matchup_period_id, teams)


def read_csv_rows(path: Path) -> tuple[list[str], list[dict[str, Any]]]:
    if not path.exists():
        return [], []
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames or []
        if (
            fieldnames[: len(HEADERS)] != HEADERS
            or len(fieldnames) != len(set(fieldnames))
            or any(
                not isinstance(field, str)
                or not (
                    STAT_FIELD_PATTERN.fullmatch(field)
                    or VARIANCE_FIELD_PATTERN.fullmatch(field)
                    or TEAM_DETAIL_FIELD_PATTERN.fullmatch(field)
                )
                for field in fieldnames[len(HEADERS) :]
            )
        ):
            raise ExportError(
                f"{path.name} has an incompatible header. Move or rename it before export."
            )
        return fieldnames, list(reader)


def existing_csv_weeks(path: Path) -> set[int]:
    weeks: set[int] = set()
    _, rows = read_csv_rows(path)
    for row in rows:
        try:
            weeks.add(int(row["week_number"]))
        except (KeyError, TypeError, ValueError):
            raise ExportError(f"{path.name} contains an invalid week_number value.")
    return weeks


def replace_csv_weeks(
    path: Path, replacements: Mapping[int, list[dict[str, Any]]]
) -> None:
    replaced_weeks = set(replacements)
    old_headers, old_rows = read_csv_rows(path)
    existing = [
        row
        for row in old_rows
        if int(row["week_number"]) not in replaced_weeks
    ]
    combined = existing + [
        row for week in sorted(replacements) for row in replacements[week]
    ]
    combined.sort(
        key=lambda row: (
            int(row.get("week_number") or 0),
            int(row.get("team_id") or 0),
            str(row.get("lineup_slot_id") or ""),
            str(row.get("player_name") or ""),
        )
    )
    fieldnames = HEADERS + sorted(
        set(old_headers[len(HEADERS) :]) | set(dynamic_stat_headers(combined)),
        key=stat_field_sort_key,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(
            {header: row.get(header, "") for header in fieldnames}
            for row in combined
        )
    temporary.replace(path)


def workbook_weeks(path: Path) -> set[int]:
    if not path.exists():
        return set()
    workbook = load_workbook(path, read_only=True)
    try:
        weeks: set[int] = set()
        for name in workbook.sheetnames:
            if name.startswith("Week "):
                try:
                    weeks.add(int(name.removeprefix("Week ")))
                except ValueError:
                    continue
        return weeks
    finally:
        workbook.close()


def workbook_has_data_dictionary(path: Path) -> bool:
    if not path.exists():
        return False
    workbook = load_workbook(path, read_only=True)
    try:
        return (
            bool(workbook.sheetnames)
            and workbook.sheetnames[0] == DATA_DICTIONARY_SHEET
        )
    finally:
        workbook.close()


def weekly_sheet_headers(sheet: Any) -> list[str]:
    if sheet.max_row < 1:
        return []
    return [
        str(value)
        for value in next(sheet.iter_rows(min_row=1, max_row=1, values_only=True))
        if value is not None
    ]


def dynamic_field_definition(field: str) -> tuple[str, str, str]:
    match = STAT_FIELD_PATTERN.fullmatch(field)
    if not match:
        variance = VARIANCE_FIELD_PATTERN.fullmatch(field)
        if variance:
            stat_id, source = variance.groups()
            source_description = {
                "actual": "statSourceId 0 (actual)",
                "projected": "statSourceId 1 (projected)",
            }.get(source, f"ESPN statSourceId {source.removeprefix('source_')}")
            return (
                "Number",
                f"ESPN variance value for statistic ID {stat_id}.",
                f"Player stats[].variance; {source_description}.",
            )
        if not TEAM_DETAIL_FIELD_PATTERN.fullmatch(field):
            raise ExportError(f"Unable to describe the workbook field {field}.")
        attribute = field.rsplit("_", 1)[-1]
        data_type = (
            "Boolean"
            if attribute == "ineligible"
            else "Number"
            if attribute in {"rank", "score", "wins", "losses", "ties"}
            else "Text or number"
        )
        return (
            data_type,
            f"Nested team score detail: {field.removeprefix('team_')}.",
            "Flattened from matchup-side tiebreak or cumulativeScore; path components are included in the column name.",
        )
    prefix, stat_id, source, split_id = match.groups()
    source_description = {
        "actual": "statSourceId 0 (actual)",
        "projected": "statSourceId 1 (projected)",
    }.get(source, f"ESPN statSourceId {source.removeprefix('source_')}")
    split_description = (
        f"; statSplitTypeId {split_id}" if split_id is not None else ""
    )
    if prefix == "raw_stat":
        return (
            "Number",
            f"Raw ESPN statistic value for ESPN statistic ID {stat_id}.",
            f"Player stats[].stats; {source_description}{split_description}.",
        )
    return (
        "Number",
        f"League-applied fantasy points for ESPN statistic ID {stat_id}.",
        f"Player stats[].appliedStats; {source_description}{split_description}.",
    )


def workbook_field_locations(workbook: Workbook) -> dict[str, set[str]]:
    locations: defaultdict[str, set[str]] = defaultdict(set)
    for sheet in workbook.worksheets:
        if not sheet.title.startswith("Week "):
            continue
        for field in weekly_sheet_headers(sheet):
            locations[field].add(sheet.title)
    return locations


def write_data_dictionary(
    workbook: Workbook, sheet: Any
) -> None:
    locations = workbook_field_locations(workbook)
    dictionary_definitions = {
        "Worksheet(s)": (
            "Text",
            "Workbook tab or tabs where the documented field appears.",
            "Workbook worksheet names.",
        ),
        "Field": (
            "Text",
            "Column name in the referenced worksheet.",
            "Weekly worksheet header.",
        ),
        "Data type": (
            "Text",
            "Expected value type; blank cells mean ESPN did not provide a value.",
            "Descriptive metadata.",
        ),
        "Definition": (
            "Text",
            "Meaning of the field.",
            "Descriptive metadata.",
        ),
        "API source / notes": (
            "Text",
            "ESPN response field or derivation used for this value.",
            "Descriptive metadata.",
        ),
    }
    rows: list[list[str]] = []
    for field in DATA_DICTIONARY_HEADERS:
        data_type, definition, source = dictionary_definitions[field]
        rows.append(
            [DATA_DICTIONARY_SHEET, field, data_type, definition, source]
        )
    for name in CONTEXT_SHEETS:
        if name not in workbook.sheetnames:
            continue
        for field, data_type, definition, source in CONTEXT_FIELD_DEFINITIONS[name]:
            rows.append([name, field, data_type, definition, source])
    week_names = sorted(
        (name for name in workbook.sheetnames if name.startswith("Week ")),
        key=lambda name: int(name.removeprefix("Week "))
        if name.removeprefix("Week ").isdigit()
        else 0,
    )
    default_location = ", ".join(week_names) if week_names else "Week N"
    for field in HEADERS:
        data_type, definition, source = FIELD_DEFINITIONS[field]
        rows.append(
            [
                ", ".join(sorted(locations.get(field, set()))) or default_location,
                field,
                data_type,
                definition,
                source,
            ]
        )
    dynamic_fields = sorted(
        (
            field
            for field in locations
            if field not in HEADERS
            and (
                STAT_FIELD_PATTERN.fullmatch(field)
                or VARIANCE_FIELD_PATTERN.fullmatch(field)
                or TEAM_DETAIL_FIELD_PATTERN.fullmatch(field)
            )
        ),
        key=stat_field_sort_key,
    )
    for field in dynamic_fields:
        data_type, definition, source = dynamic_field_definition(field)
        rows.append(
            [
                ", ".join(sorted(locations[field], key=lambda name: int(name[5:]))),
                field,
                data_type,
                definition,
                source,
            ]
        )

    sheet.delete_rows(1, sheet.max_row)
    sheet.merge_cells(
        start_row=1,
        start_column=1,
        end_row=1,
        end_column=len(DATA_DICTIONARY_HEADERS),
    )
    sheet.cell(1, 1, "ESPN Fantasy Football Data Dictionary")
    sheet.merge_cells(
        start_row=2,
        start_column=1,
        end_row=2,
        end_column=len(DATA_DICTIONARY_HEADERS),
    )
    sheet.cell(
        2,
        1,
        "Context tabs (League Settings, Teams, Schedule, Transactions, NFL Teams, "
        "NFL Schedule) are refreshed on every run. Each Week N tab contains one row "
        "per rostered player and team for that "
        "scoring week. Team and matchup fields repeat for each player. Dynamic "
        "statistic columns use ESPN stat IDs; blank means unavailable or not "
        "returned, while zero is a reported zero.",
    )
    for column, header in enumerate(DATA_DICTIONARY_HEADERS, start=1):
        sheet.cell(4, column, header)
    for row_number, row in enumerate(rows, start=5):
        for column, value in enumerate(row, start=1):
            sheet.cell(row_number, column, value)
    sheet.freeze_panes = "A5"
    sheet.auto_filter.ref = (
        f"A4:E{sheet.max_row}" if sheet.max_row >= 4 else "A4:E4"
    )
    for column, width in enumerate((24, 34, 20, 72, 72), start=1):
        sheet.column_dimensions[get_column_letter(column)].width = width
    sheet.row_dimensions[1].height = 24
    sheet.row_dimensions[2].height = 42
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF", size=14)
        cell.fill = PatternFill("solid", fgColor="17365D")
    for cell in sheet[2]:
        cell.font = Font(italic=True, color="404040")
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    for cell in sheet[4]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="4472C4")
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    for row in sheet.iter_rows(min_row=5, min_col=1, max_col=5):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)


def local_timestamp(milliseconds: Any) -> str:
    if not isinstance(milliseconds, (int, float)) or milliseconds <= 0:
        return ""
    return (
        datetime.fromtimestamp(milliseconds / 1000, tz=timezone.utc)
        .astimezone()
        .strftime("%Y-%m-%d %I:%M %p %Z")
    )


def manager_first_names(payload: Mapping[str, Any]) -> dict[int, str]:
    members = {
        member.get("id"): str(member.get("firstName") or "").strip()
        for member in payload.get("members") or []
        if isinstance(member, dict)
    }
    names: dict[int, str] = {}
    for team in payload.get("teams") or []:
        if not isinstance(team, dict) or not isinstance(team.get("id"), int):
            continue
        owners = team.get("owners") or []
        if not owners and team.get("primaryOwner"):
            owners = [team["primaryOwner"]]
        first_names = [members.get(owner, "") for owner in owners]
        names[team["id"]] = " & ".join(name for name in first_names if name)
    return names


def matchup_weeks(payload: Mapping[str, Any]) -> dict[int, list[int]]:
    schedule_settings = (payload.get("settings") or {}).get("scheduleSettings") or {}
    periods: dict[int, list[int]] = {}
    for period, weeks in (schedule_settings.get("matchupPeriods") or {}).items():
        try:
            period_id = int(period)
        except (TypeError, ValueError):
            continue
        if isinstance(weeks, list):
            periods[period_id] = sorted(week for week in weeks if isinstance(week, int))
    return periods


def league_settings_rows(
    payload: Mapping[str, Any], completed_cutoff: int
) -> list[dict[str, Any]]:
    settings = payload.get("settings") or {}
    schedule = settings.get("scheduleSettings") or {}
    scoring = settings.get("scoringSettings") or {}
    acquisition = settings.get("acquisitionSettings") or {}
    trade = settings.get("tradeSettings") or {}
    status = payload.get("status") or {}
    regular_periods = schedule.get("matchupPeriodCount")
    periods = matchup_weeks(payload)
    regular_weeks = [
        week
        for period, weeks in periods.items()
        if isinstance(regular_periods, int) and period <= regular_periods
        for week in weeks
    ]
    playoff_weeks = [
        week
        for period, weeks in periods.items()
        if isinstance(regular_periods, int) and period > regular_periods
        for week in weeks
    ]
    final_week = status.get("finalScoringPeriod")
    if not playoff_weeks and regular_weeks and isinstance(final_week, int):
        playoff_weeks = list(range(max(regular_weeks) + 1, final_week + 1))
    slot_counts = (settings.get("rosterSettings") or {}).get("lineupSlotCounts") or {}
    lineup = "; ".join(
        f"{LINEUP_SLOT_NAMES.get(int(slot), slot)}: {count}"
        for slot, count in sorted(slot_counts.items(), key=lambda item: int(item[0]))
        if isinstance(count, int) and count > 0
    )
    reception_points = next(
        (
            item.get("points")
            for item in scoring.get("scoringItems") or []
            if isinstance(item, dict) and item.get("statId") == 53
        ),
        "",
    )
    divisions = "; ".join(
        str(division.get("name") or division.get("id"))
        for division in schedule.get("divisions") or []
        if isinstance(division, dict)
    )
    budget_used = acquisition.get("isUsingAcquisitionBudget")

    def describe(name: str, value: Any, description: str) -> dict[str, Any]:
        if isinstance(value, list):
            value = ", ".join(str(item) for item in value)
        return {"setting": name, "value": first_not_none(value), "description": description}

    return [
        describe("League name", settings.get("name"), "ESPN league name."),
        describe("Season", payload.get("seasonId"), "NFL season year."),
        describe("Team count", len(payload.get("teams") or []), "Fantasy teams in the league."),
        describe("Workbook refreshed", datetime.now().astimezone().strftime("%Y-%m-%d %I:%M %p %Z"), "Time the context sheets were refreshed."),
        describe("Current scoring week", current_scoring_period(payload), "ESPN's current NFL scoring week; it may still be in progress."),
        describe("Latest completed week exported", completed_cutoff, "Most recent completed week eligible for a Week N worksheet."),
        describe("Regular-season weeks", f"{min(regular_weeks)}-{max(regular_weeks)}" if regular_weeks else "", "Weeks counted toward the regular-season standings."),
        describe("Playoff weeks", f"{min(playoff_weeks)}-{max(playoff_weeks)}" if playoff_weeks else "", "Weeks used for playoff matchups."),
        describe("Final scoring week", final_week, "Last fantasy scoring week of the season."),
        describe("Playoff teams", schedule.get("playoffTeamCount"), "Teams that qualify for the playoff bracket."),
        describe("Playoff seeding rule", schedule.get("playoffSeedingRule"), "ESPN's primary playoff seeding method."),
        describe("Playoff reseeding", schedule.get("playoffReseed"), "Whether the bracket reseeds after each round."),
        describe("Weeks per playoff matchup", schedule.get("playoffMatchupPeriodLength"), "Scoring weeks in each playoff round."),
        describe("Divisions", divisions, "League division names."),
        describe("Regular-season tie rule", scoring.get("matchupTieRule"), "How ESPN breaks regular-season matchup ties."),
        describe("Playoff tie rule", scoring.get("playoffMatchupTieRule"), "How ESPN breaks playoff matchup ties."),
        describe("Home-team bonus", scoring.get("homeTeamBonus"), "Bonus points awarded to home teams, if any."),
        describe("Points per reception", reception_points, "Fantasy points per reception (ESPN stat ID 53)."),
        describe("Starting lineup", lineup, "Lineup slot counts, including bench and injured reserve."),
        describe("Waiver type", acquisition.get("acquisitionType"), "ESPN player-acquisition system."),
        describe("FAAB budget in use", budget_used, "Whether waiver claims use a free-agent acquisition budget."),
        describe("FAAB budget", acquisition.get("acquisitionBudget") if budget_used else "Not used", "Season FAAB budget when enabled."),
        describe("Acquisition limit", acquisition.get("acquisitionLimit"), "Season acquisition limit; -1 means unlimited."),
        describe("Waiver period hours", acquisition.get("waiverHours"), "Hours a dropped player remains on waivers."),
        describe("Waiver process days", acquisition.get("waiverProcessDays"), "Days ESPN processes waiver claims."),
        describe("Waiver order resets", acquisition.get("waiverOrderReset"), "Whether waiver priority resets weekly."),
        describe("Trade deadline", local_timestamp(trade.get("deadlineDate")), "Last time trades may be accepted."),
        describe("Trade veto votes required", trade.get("vetoVotesRequired"), "Votes needed to veto a trade."),
    ]


def team_context_rows(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    managers = manager_first_names(payload)
    divisions = {
        division.get("id"): division.get("name") or ""
        for division in ((payload.get("settings") or {}).get("scheduleSettings") or {}).get("divisions") or []
        if isinstance(division, dict)
    }
    rows: list[dict[str, Any]] = []
    for team in payload.get("teams") or []:
        if not isinstance(team, dict) or not isinstance(team.get("id"), int):
            continue
        record = ((team.get("record") or {}).get("overall") or {})
        counter = team.get("transactionCounter") or {}
        rows.append(
            {
                "team_id": team["id"],
                "team_name": team_name(team),
                "team_abbreviation": team.get("abbrev") or "",
                "manager_first_names": managers.get(team["id"], ""),
                "division_name": divisions.get(team.get("divisionId"), ""),
                "wins": first_not_none(record.get("wins")),
                "losses": first_not_none(record.get("losses")),
                "ties": first_not_none(record.get("ties")),
                "win_percentage": first_not_none(record.get("percentage")),
                "points_for": first_not_none(record.get("pointsFor")),
                "points_against": first_not_none(record.get("pointsAgainst")),
                "games_back": first_not_none(record.get("gamesBack")),
                "streak_type": first_not_none(record.get("streakType")),
                "streak_length": first_not_none(record.get("streakLength")),
                "playoff_seed": first_not_none(team.get("playoffSeed")),
                "current_projected_rank": first_not_none(team.get("currentProjectedRank")),
                "waiver_rank": first_not_none(team.get("waiverRank")),
                "acquisitions": first_not_none(counter.get("acquisitions")),
                "drops": first_not_none(counter.get("drops")),
                "trades": first_not_none(counter.get("trades")),
                "move_to_ir": first_not_none(counter.get("moveToIR")),
                "move_to_active": first_not_none(counter.get("moveToActive")),
            }
        )
    return sorted(rows, key=lambda row: (row["playoff_seed"] or 99, row["team_id"]))


def schedule_context_rows(
    payload: Mapping[str, Any], completed_cutoff: int
) -> list[dict[str, Any]]:
    teams = build_team_lookup(payload)
    managers = manager_first_names(payload)
    periods = matchup_weeks(payload)
    regular_periods = ((payload.get("settings") or {}).get("scheduleSettings") or {}).get("matchupPeriodCount")
    current = current_scoring_period(payload) or 0
    rows: list[dict[str, Any]] = []
    for matchup in payload.get("schedule") or []:
        if not isinstance(matchup, dict):
            continue
        period = matchup.get("matchupPeriodId")
        weeks = periods.get(period, [period] if isinstance(period, int) else [])
        if weeks and max(weeks) <= completed_cutoff:
            status = "Final"
        elif weeks and min(weeks) <= current:
            status = "In progress"
        else:
            status = "Upcoming"
        home = matchup.get("home") or {}
        away = matchup.get("away") or {}
        home_id = home.get("teamId")
        away_id = away.get("teamId")
        home_points = home.get("totalPoints") if status != "Upcoming" else ""
        away_points = away.get("totalPoints") if status != "Upcoming" and away else ""
        winner = matchup.get("winner")
        winner_name = {
            "HOME": teams.get(home_id, {}).get("name", ""),
            "AWAY": teams.get(away_id, {}).get("name", ""),
            "TIE": "TIE",
        }.get(winner, "") if status == "Final" else ""
        margin = (
            round(abs(float(home_points) - float(away_points)), 2)
            if status == "Final"
            and isinstance(home_points, (int, float))
            and isinstance(away_points, (int, float))
            else ""
        )
        rows.append(
            {
                "matchup_period_id": first_not_none(period),
                "scoring_weeks": ", ".join(str(week) for week in weeks),
                "season_phase": "Playoffs"
                if isinstance(regular_periods, int) and isinstance(period, int) and period > regular_periods
                else "Regular season",
                "matchup_id": first_not_none(matchup.get("id")),
                "game_status": status,
                "playoff_tier_type": first_not_none(matchup.get("playoffTierType")),
                "home_team_id": first_not_none(home_id),
                "home_team_name": teams.get(home_id, {}).get("name", ""),
                "home_manager_first_names": managers.get(home_id, ""),
                "home_points": first_not_none(home_points),
                "away_team_id": first_not_none(away_id),
                "away_team_name": teams.get(away_id, {}).get("name", "") if away else "BYE",
                "away_manager_first_names": managers.get(away_id, ""),
                "away_points": first_not_none(away_points),
                "winner_team_name": winner_name,
                "point_margin": margin,
            }
        )
    return sorted(rows, key=lambda row: (row["matchup_period_id"] or 0, row["matchup_id"] or 0))


def fetch_pro_teams(
    session: requests.Session, env: Mapping[str, str]
) -> list[dict[str, Any]]:
    payload = request_json(
        session,
        f"{BASE_URL}/games/{env['ESPN_GAME_CODE']}/seasons/{env['ESPN_SEASON_ID']}",
        [("view", "proTeamSchedules_wl")],
    )
    teams = (payload.get("settings") or {}).get("proTeams") or []
    if not teams:
        raise ExportError("ESPN returned no NFL team schedule data.")
    return [team for team in teams if isinstance(team, dict)]


def nfl_team_rows(pro_teams: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        (
            {
                "pro_team_id": team.get("id"),
                "abbreviation": team.get("abbrev") or "",
                "team_name": f"{team.get('location') or ''} {team.get('name') or ''}".strip(),
                "bye_week": first_not_none(team.get("byeWeek")),
            }
            for team in pro_teams
            if team.get("id")
        ),
        key=lambda row: row["abbreviation"],
    )


def nfl_schedule_rows(pro_teams: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    abbreviations = {team.get("id"): team.get("abbrev") or "" for team in pro_teams}
    games: dict[Any, dict[str, Any]] = {}
    for team in pro_teams:
        for week, week_games in (team.get("proGamesByScoringPeriod") or {}).items():
            for game in week_games or []:
                if not isinstance(game, dict) or game.get("id") in games:
                    continue
                games[game.get("id")] = {
                    "scoring_week": int(week),
                    "game_id": game.get("id"),
                    "kickoff_local": local_timestamp(game.get("date")),
                    "away_team": abbreviations.get(game.get("awayProTeamId"), ""),
                    "home_team": abbreviations.get(game.get("homeProTeamId"), ""),
                    "stats_official": first_not_none(game.get("statsOfficial")),
                    "_sort": game.get("date") or 0,
                }
    rows = sorted(games.values(), key=lambda row: (row["scoring_week"], row["_sort"]))
    for row in rows:
        row.pop("_sort")
    return rows


def fetch_player_lookup(
    session: requests.Session,
    env: Mapping[str, str],
    player_ids: Iterable[int],
) -> dict[int, dict[str, Any]]:
    ids = sorted(set(player_ids))
    lookup: dict[int, dict[str, Any]] = {}
    for start in range(0, len(ids), 50):
        chunk = ids[start : start + 50]
        try:
            response = session.get(
                league_url(env),
                params=[("view", "kona_player_info")],
                headers={
                    "X-Fantasy-Filter": json.dumps(
                        {"players": {"filterIds": {"value": chunk}}}
                    )
                },
                timeout=(10, 45),
            )
            response.raise_for_status()
            players = response.json().get("players") or []
        except (requests.RequestException, ValueError) as exc:
            raise ExportError(f"ESPN player lookup failed: {exc}") from exc
        for entry in players:
            player = (entry or {}).get("player") or {}
            if isinstance(player.get("id"), int):
                lookup[player["id"]] = player
    return lookup


def transaction_rows(
    session: requests.Session,
    env: Mapping[str, str],
    payload: Mapping[str, Any],
    pro_teams: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    current = current_scoring_period(payload) or 0
    transactions: dict[str, dict[str, Any]] = {}
    for week in range(1, current + 1):
        response = request_json(
            session, league_url(env), repeated_view_params(("mTransactions2",), week)
        )
        for transaction in response.get("transactions") or []:
            if (
                isinstance(transaction, dict)
                and transaction.get("status") == "EXECUTED"
                and isinstance(transaction.get("scoringPeriodId"), int)
                and transaction["scoringPeriodId"] >= 1
            ):
                transactions[str(transaction.get("id"))] = transaction

    moves = [
        (transaction, item)
        for transaction in transactions.values()
        for item in transaction.get("items") or []
        if isinstance(item, dict) and item.get("type") != "LINEUP"
    ]
    players = fetch_player_lookup(
        session,
        env,
        (item["playerId"] for _, item in moves if isinstance(item.get("playerId"), int)),
    )
    teams = build_team_lookup(payload)
    abbreviations = {team.get("id"): team.get("abbrev") or "" for team in pro_teams}

    def side_name(team_id: Any, transaction_type: str) -> str:
        if isinstance(team_id, int) and team_id > 0:
            return teams.get(team_id, {}).get("name", f"Team {team_id}")
        return "Waivers" if transaction_type == "WAIVER" else "Free agency"

    rows: list[dict[str, Any]] = []
    for transaction, item in moves:
        player = players.get(item.get("playerId"), {})
        transaction_type = str(transaction.get("type") or "")
        rows.append(
            {
                "transaction_id": transaction.get("id"),
                "scoring_week": transaction.get("scoringPeriodId"),
                "processed_local": local_timestamp(transaction.get("processDate")),
                "transaction_type": transaction_type,
                "team_id": first_not_none(transaction.get("teamId")),
                "team_name": teams.get(transaction.get("teamId"), {}).get("name", ""),
                "action": item.get("type") or "",
                "player_id": first_not_none(item.get("playerId")),
                "player_name": player.get("fullName") or "",
                "player_position": POSITION_NAMES.get(player.get("defaultPositionId"), ""),
                "player_nfl_team": abbreviations.get(player.get("proTeamId"), ""),
                "from_team_name": side_name(item.get("fromTeamId"), transaction_type),
                "to_team_name": side_name(item.get("toTeamId"), transaction_type),
                "bid_amount": first_not_none(transaction.get("bidAmount")),
                "_sort": transaction.get("processDate") or 0,
            }
        )
    rows.sort(key=lambda row: (row["_sort"], str(row["transaction_id"]), row["action"]))
    for row in rows:
        row.pop("_sort")
    return rows


def build_context_sheets(
    session: requests.Session, env: Mapping[str, str], payload: Mapping[str, Any]
) -> dict[str, list[dict[str, Any]]]:
    cutoff = completed_week_cutoff(payload)
    pro_teams = fetch_pro_teams(session, env)
    return {
        "League Settings": league_settings_rows(payload, cutoff),
        "Teams": team_context_rows(payload),
        "Schedule": schedule_context_rows(payload, cutoff),
        "Transactions": transaction_rows(session, env, payload, pro_teams),
        "NFL Teams": nfl_team_rows(pro_teams),
        "NFL Schedule": nfl_schedule_rows(pro_teams),
    }


def write_context_sheet(sheet: Any, name: str, rows: Sequence[Mapping[str, Any]]) -> None:
    headers = [field for field, *_ in CONTEXT_FIELD_DEFINITIONS[name]]
    sheet.append(headers)
    for row in rows:
        sheet.append([row.get(header, "") for header in headers])
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="2F5597")
    for column_index, header in enumerate(headers, start=1):
        values = [str(header)] + [str(row.get(header, "")) for row in rows[:250]]
        width = min(max(len(value) for value in values) + 2, 60)
        sheet.column_dimensions[get_column_letter(column_index)].width = width


def order_workbook_sheets(workbook: Workbook) -> None:
    def rank(sheet: Any) -> tuple[int, int]:
        title = sheet.title
        if title == DATA_DICTIONARY_SHEET:
            return (0, 0)
        if title in CONTEXT_SHEETS:
            return (1, CONTEXT_SHEETS.index(title))
        suffix = title.removeprefix("Week ")
        if title.startswith("Week ") and suffix.isdigit():
            return (2, int(suffix))
        return (3, 0)

    workbook._sheets.sort(key=rank)


def update_workbook(
    path: Path,
    replacements: Mapping[int, list[dict[str, Any]]],
    context: Optional[Mapping[str, Sequence[Mapping[str, Any]]]] = None,
) -> None:
    if path.exists():
        workbook = load_workbook(path)
    else:
        workbook = Workbook()
        workbook.remove(workbook.active)
    if DATA_DICTIONARY_SHEET in workbook.sheetnames:
        del workbook[DATA_DICTIONARY_SHEET]
    dictionary = workbook.create_sheet(DATA_DICTIONARY_SHEET, 0)
    for name, rows in (context or {}).items():
        if name not in CONTEXT_FIELD_DEFINITIONS:
            raise ExportError(f"Unknown context worksheet {name}.")
        if name in workbook.sheetnames:
            del workbook[name]
        write_context_sheet(workbook.create_sheet(name), name, rows)
    for week in sorted(replacements):
        title = f"Week {week}"
        if title in workbook.sheetnames:
            del workbook[title]
        insert_at = 1 + sum(
            1
            for name in workbook.sheetnames
            if name.startswith("Week ")
            and name.removeprefix("Week ").isdigit()
            and int(name.removeprefix("Week ")) < week
        )
        sheet = workbook.create_sheet(title, insert_at)
        headers = HEADERS + dynamic_stat_headers(replacements[week])
        sheet.append(headers)
        for row in replacements[week]:
            sheet.append([row.get(header, "") for header in headers])
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="4472C4")
        for column_index, header in enumerate(headers, start=1):
            values = [str(header)]
            for cell in sheet.iter_cols(
                min_col=column_index,
                max_col=column_index,
                min_row=2,
                max_row=min(sheet.max_row, 250),
            ):
                values.extend(str(item.value or "") for item in cell)
            width = min(max(len(value) for value in values) + 2, 42)
            sheet.column_dimensions[get_column_letter(column_index)].width = width
    write_data_dictionary(workbook, dictionary)
    order_workbook_sheets(workbook)
    workbook.active = 0
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp.xlsx")
    workbook.save(temporary)
    workbook.close()
    temporary.replace(path)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    load_dotenv(Path(args.env_file))
    env = require_env(
        (
            "ESPN_LEAGUE_ID",
            "ESPN_SEASON_ID",
            "ESPN_GAME_CODE",
            "ESPN_ESPN_S2",
            "ESPN_SWID",
        )
    )
    output_dir = Path(
        args.output_dir
        or os.getenv("ESPN_OUTPUT_DIR", "").strip()
        or DEFAULT_OUTPUT_DIR
    ).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / args.output_file
    workbook_path = output_dir / args.workbook_file
    schema_path = output_dir / args.schema_file

    session = make_session(env)
    endpoint = league_url(env)
    discovery = request_json(
        session, endpoint, repeated_view_params(VIEWS)
    )
    if str(discovery.get("id", "")) != env["ESPN_LEAGUE_ID"]:
        raise ExportError(
            "Authenticated payload did not identify the configured league. "
            "No export was written."
        )
    write_schema_snapshot(schema_path, discovery, endpoint)
    print(f"Schema evaluation written to: {schema_path}")
    print(
        "Detected root fields: "
        + ", ".join(sorted(str(key) for key in discovery.keys()))
    )
    if args.probe_only:
        print("Probe complete; no CSV or workbook data was changed.")
        return 0

    context = build_context_sheets(session, env, discovery)
    print(
        "Context validated: "
        + ", ".join(f"{name} ({len(rows)} rows)" for name, rows in context.items())
    )
    candidate_weeks = determine_weeks(
        discovery, args.week_start, args.week_end, args.include_current
    )
    if not candidate_weeks:
        update_workbook(workbook_path, {}, context)
        print("No completed regular-season weeks are available yet.")
        print(f"Context sheets refreshed: {workbook_path}")
        return 0

    csv_weeks = existing_csv_weeks(csv_path)
    xlsx_weeks = workbook_weeks(workbook_path)
    if args.force_refresh:
        selected_weeks = candidate_weeks
    else:
        selected_weeks = [
            week
            for week in candidate_weeks
            if week not in csv_weeks or week not in xlsx_weeks
        ]
    if not selected_weeks:
        update_workbook(workbook_path, {}, context)
        print("All completed weeks already exist in both outputs; weekly data unchanged.")
        print(f"Context sheets refreshed: {workbook_path}")
        return 0

    teams = build_team_lookup(discovery)
    replacements: dict[int, list[dict[str, Any]]] = {}
    for week in selected_weeks:
        period = matchup_period_for_week(discovery, week)
        rows = fetch_week(session, env, week, period, teams)
        replacements[week] = rows
        print(
            f"Week {week}: validated {len(rows)} roster rows and "
            f"{len(dynamic_stat_headers(rows))} dynamic columns"
        )

    replace_csv_weeks(csv_path, replacements)
    update_workbook(workbook_path, replacements, context)
    print(f"CSV updated: {csv_path}")
    print(f"Workbook updated: {workbook_path}")
    print("Updated sheets: " + ", ".join(f"Week {week}" for week in selected_weeks))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ExportError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
