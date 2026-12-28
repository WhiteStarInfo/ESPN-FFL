# ESPN-FFL: ESPN Fantasy Football league exporter

[![tests](https://github.com/WhiteStarInfo/ESPN-FFL/actions/workflows/tests.yml/badge.svg)](https://github.com/WhiteStarInfo/ESPN-FFL/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A credential-safe, read-only, repeatable Python pipeline that pulls weekly league,
team, and player data from a **private ESPN fantasy football league** (you must be a
member; co-manager/admin works) through ESPN's unofficial read API. It produces:

- an Excel workbook with a `Data Dictionary` tab, six context tabs, and one
  `Week N` tab per completed week;
- a flat CSV analytics matrix (one row per rostered player, team, and week);
- a value-free API schema snapshot that detects ESPN payload changes;
- an AI newsletter prompt ([prompts/league_newsletter_prompt.md](prompts/league_newsletter_prompt.md))
  that turns the workbook into a weekly league newsletter and video script.

AI agents: read [AGENTS.md](AGENTS.md) first. It covers the architecture, ESPN API
quirks, security rules, and a season-rollover checklist.

> **Disclaimer:** This is an independent, personal project. It is not affiliated
> with, endorsed by, or supported by ESPN or The Walt Disney Company. It uses ESPN's
> undocumented, unofficial API, which can change or stop working at any time. Use it
> only for read-only access to leagues you belong to, with your own credentials, and
> follow ESPN's terms of use. No league data is included in this repository.

**Status:** last verified against the live API during the **2026 NFL season
(December 2026)**. Tested on Python 3.12 and 3.14; CI runs on Linux and Windows.

## Start here: working with the ESPN Fantasy API

ESPN publishes no official schema. Every endpoint here was verified against live responses.

- **[API Schema Map](docs/ESPN_API_Schema_Map.md)**: endpoints, views, an object
  diagram, how to join teams/players/matchups, ID lookups (positions, lineup slots,
  stat IDs, pro teams), enums, quirks, and every observed field path.
- **[Machine-readable map](docs/espn_api_schema_map_2026.json)** for tooling.

Minimal authenticated read (see [Credentials](#credentials) for the cookie values):

```python
import os
import requests

league_id = os.environ["ESPN_LEAGUE_ID"]
season = os.environ.get("ESPN_SEASON_ID", "2026")
url = (
    "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl"
    f"/seasons/{season}/segments/0/leagues/{league_id}"
)
cookies = {"espn_s2": os.environ["ESPN_ESPN_S2"], "SWID": os.environ["ESPN_SWID"]}

resp = requests.get(url, params={"view": ["mTeam", "mSettings"]}, cookies=cookies, timeout=30)
resp.raise_for_status()
league = resp.json()
print(league["settings"]["name"], "-", len(league["teams"]), "teams")
```

Private leagues return HTTP 401 without the cookies.

## Repository layout

| Path | Purpose |
|---|---|
| `espn_fantasy_weekly_export.py` | Exporter (probe, weekly export, context tabs, workbook/CSV writers) |
| `test_espn_fantasy_weekly_export.py` | Offline unit tests (`python -m unittest`) |
| `requirements.txt` | `requests`, `openpyxl` |
| `.env.example` | Credential template (placeholders only) |
| `prompts/league_newsletter_prompt.md` | Newsletter prompt ("Commissioner's Auction League Update") |
| `tools/build_newsletter_prompt_docx.py` | Optional: converts the prompt to Word (`pip install python-docx`) |
| `docs/ESPN_API_Schema_Map.md` | **API Schema Map**: endpoints, object diagram, joins, ID lookups, enums, quirks, every observed path |
| `docs/espn_api_schema_map_2026.json` | Machine-readable version of the schema map |
| `docs/espn_api_schema_snapshot_2026.json` | 2026 baseline of ESPN field paths/types (no values) for drift comparison |
| `AGENTS.md` | Handoff guide for AI coding agents |
| `.github/workflows/tests.yml` | CI: offline tests on Linux and Windows, Python 3.12 and 3.14 |
| `LICENSE` | MIT |

## Setup

Windows (PowerShell):

```powershell
git clone https://github.com/WhiteStarInfo/ESPN-FFL.git
Set-Location ESPN-FFL
python -m pip install -r requirements.txt
```

macOS / Linux:

```bash
git clone https://github.com/WhiteStarInfo/ESPN-FFL.git
cd ESPN-FFL
python3 -m pip install -r requirements.txt
```

### Credentials

1. Copy `.env.example` to a private folder **outside** the repo and outside
   OneDrive or other synced folders (for example, `C:\FFL-Private\espn-ffl.env` or
   `~/ffl-private/espn-ffl.env`). Give it a new name such as `espn-ffl.env`. Don't keep
   the name `.env.example`, because git deliberately tracks that name for the template.
2. Fill in `ESPN_LEAGUE_ID` (the `leagueId` in the league URL), `ESPN_SEASON_ID`
   (the NFL season start year), `ESPN_GAME_CODE=ffl`, and optionally
   `ESPN_OUTPUT_DIR` (where exports are saved).
3. Sign in at fantasy.espn.com. Open browser DevTools (F12), then
   Application > Cookies > `https://fantasy.espn.com`. Copy:
   - `espn_s2` into `ESPN_ESPN_S2`;
   - `SWID` into `ESPN_SWID`, including the braces `{...}`.
4. Treat both values as passwords. Don't paste them into chat, code, logs, or commits.
   When they expire, you'll get HTTP 401. Fix it by copying fresh cookies.

## Running

Examples use PowerShell. On macOS/Linux, use `python3 ./espn_fantasy_weekly_export.py`
with the same flags.

```powershell
# 1. Evaluate the current API schema only (no league data is written)
python -B .\espn_fantasy_weekly_export.py --env-file "<env>" --probe-only

# 2. Weekly run: adds every missing completed week and refreshes context tabs
python -B .\espn_fantasy_weekly_export.py --env-file "<env>"

# Replace a corrected week
python -B .\espn_fantasy_weekly_export.py --env-file "<env>" --week-start 5 --week-end 5 --force-refresh

# Capture a final week that ESPN has not yet marked complete (end of season)
python -B .\espn_fantasy_weekly_export.py --env-file "<env>" --week-end 16 --include-current --force-refresh

# Write to a different folder
python -B .\espn_fantasy_weekly_export.py --env-file "<env>" --output-dir "D:\FFL 2027"
```

Outputs go to `--output-dir` if given, otherwise `ESPN_OUTPUT_DIR` from the env file,
otherwise an `exports` folder next to the script (git-ignored):

- `espn_fantasy_weekly_export.xlsx`
- `espn_fantasy_weekly_export.csv`
- `espn_api_schema_snapshot.json`

Close the workbook in Excel before a run. Writes are atomic: the workbook is saved
to a temp file, then swapped into place. Runs are idempotent, so completed weeks
that already exist are skipped.

## Tests

```powershell
python -B -m unittest -v test_espn_fantasy_weekly_export.py
```

## Pipeline

1. Load credentials from process environment variables or `--env-file`.
2. Authenticate to `lm-api-reads.fantasy.espn.com` (read-only), with bounded retries.
3. Probe the schema. Verify the league ID, record paths and types, and fail if
   player boxscore data is missing.
4. Calculate the completed-week cutoff from ESPN status (current scoring period − 1).
   Week 0 (preseason) is always excluded.
5. Fetch each missing week independently and flatten it to one row per rostered
   player, team, and week, with dynamic stat-ID columns.
6. Append to or replace weeks in the CSV, and rebuild the `Week N` tabs and the Data Dictionary.
7. Refresh context tabs: League Settings, Teams, Schedule, Transactions,
   NFL Teams, NFL Schedule.

## Privacy

Exports contain league data and manager first names. The exporter never writes last
names, member IDs, or cookies. `.gitignore` blocks `.env*` (except the
`.env.example` template), `*.xlsx`, `*.csv`, `*.docx`, and `exports/`, so keep
outputs out of this repository.

## Support and contributions

This is a personal project, provided as-is with no support commitment. Issues are
welcome, especially reports of ESPN API changes (schema drift). Please include the
endpoint, view, and field path, and **never** include cookies, league IDs, or league
data. Pull requests should keep the offline tests passing.

## AI assistance

Built with AI assistance (GitHub Copilot). The code was reviewed, tested, and verified
against the live API.

## License

[MIT](LICENSE)

---

Created by Dave Conn
