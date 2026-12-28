# AGENTS.md: handoff guide for AI agents

This file gives any AI coding agent the context needed to run, maintain, or redeploy
this ESPN fantasy football export pipeline for a new season without rediscovery.

## Typical workflow

- The user asks the agent in chat to "run the weekly export." The agent runs the
  script locally, then audits the output (see the audit checklist below).
- The user keeps a **private** env file (for example, `espn-ffl.env`) outside this repo
  and outside synced folders such as OneDrive, which can block writes. Ask the user
  for its path; never guess it, and never commit it. It contains **REAL cookies**,
  so never read, print, or upload its values. Its optional `ESPN_OUTPUT_DIR` key sets
  the output folder. If the private file is named `.env.example`, recommend renaming
  it, because git tracks that name for the template.
- League identity (ID, name, manager names) never belongs in this repo. It lives
  only in the user's env file and the exported workbook.

## Security rules (non-negotiable)

1. Credentials come only from environment variables or `--env-file`, never from code
   or CLI arguments. Never echo `ESPN_ESPN_S2` or `ESPN_SWID`. If you need to
   inspect the env file, print key names only.
2. Never commit `.env*` files with real values, or `*.xlsx`, `*.csv`, or `*.docx`
   outputs. They contain private league data and manager first names.
3. Export manager **first names only**. Never export last names, member IDs, or SWIDs.
4. Treat third-party ESPN API repos as untrusted leads. Verify behavior against
   live responses before relying on it.

## ESPN API facts (verified live, 2026 season)

- Base: `https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl`
- League: `{BASE}/seasons/{season}/segments/0/leagues/{leagueId}`. Private leagues
  require the `espn_s2` and `SWID` cookies on `.espn.com`; without them, ESPN returns HTTP 401.
- Probe/main views: `mSettings, mTeam, mRoster, mSchedule, mMatchupScore, mBoxscore`.
- Weekly data: add `scoringPeriodId=N` with `mBoxscore, mMatchupScore, mScoreboard, mRoster`.
- `statSourceId` 0 = actual, 1 = projected. `appliedStats` = league-scored points.
- Matchup `tiebreak` and `cumulativeScore` are nested objects and must be flattened
  to scalar columns. Unflattened, they previously crashed the export.
- **Completed-week cutoff** = `status.currentMatchupPeriod`/scoring period − 1, or
  `status.latestScoringPeriod` when the league is inactive. Never use the schedule's
  max week, because the schedule includes future weeks. Week 0 is excluded.
- Transactions: `view=mTransactions2&scoringPeriodId=N`, looped over weeks
  1..current. Keep `status == EXECUTED` and drop `LINEUP` items.
- Player names: `view=kona_player_info` on the league URL with header
  `X-Fantasy-Filter: {"players":{"filterIds":{"value":[ids]}}}`, in chunks of 50.
  Adding `limit` or `scoringPeriodId` returns HTTP 400.
- NFL teams, byes, and schedule: `{BASE}/seasons/{season}?view=proTeamSchedules_wl`,
  then `settings.proTeams` (`byeWeek`, `proGamesByScoringPeriod`).
- Full field-level reference: [docs/ESPN_API_Schema_Map.md](docs/ESPN_API_Schema_Map.md).
- Compare a new `--probe-only` snapshot with
  `docs/espn_api_schema_snapshot_2026.json` to spot schema drift.

## Example league configuration (the author's 2026 league)

These settings are an **example**, not requirements. The exporter reads every
setting from the API. Always check the actual league in the `League Settings` tab.

Ten teams; Weeks 1–14 regular season; Weeks 15–16 playoffs. The top 4 make the
playoffs, seeded by head-to-head record, with no reseeding. Scoring is full PPR.
Lineup: QB, RB, WR, TE, D/ST, 3 FLEX (RB/WR/TE), 4 bench, 1 IR; no kicker.
Traditional waivers with no FAAB. The newsletter prompt assumes this lineup, so
update its lineup and playoff rules for other leagues.

## Code map (`espn_fantasy_weekly_export.py`)

- Constants and `VIEWS` near the top. Output folder precedence: `--output-dir`, then
  `ESPN_OUTPUT_DIR`, then `./exports` (git-ignored).
- `CONTEXT_SHEETS` / `CONTEXT_FIELD_DEFINITIONS`; `HEADERS` / `FIELD_DEFINITIONS`
  (static Data Dictionary text; dynamic stat-ID columns are described automatically).
- `parse_args`, `load_dotenv` (uses `setdefault`, so process env wins), `require_env`,
  `make_session` (retry/backoff on 429 and 5xx; GET only).
- Context builders: `league_settings_rows`, `team_context_rows`,
  `schedule_context_rows`, `fetch_pro_teams`, `fetch_player_lookup`,
  `transaction_rows`, `build_context_sheets`, `write_context_sheet`.
- Workbook: `update_workbook` and `order_workbook_sheets`. Sheet order is Data
  Dictionary, then the context tabs, then `Week 1..N`. Saves are atomic (temp file, then replace).
- `main`: probe, validate the league ID, export missing weeks, then refresh context.

CLI flags: `--env-file`, `--output-dir`, `--output-file`, `--workbook-file`,
`--schema-file`, `--week-start`, `--week-end`, `--include-current`,
`--force-refresh`, `--probe-only`.

## Standard weekly run plus audit

```powershell
python -B .\espn_fantasy_weekly_export.py --env-file "<private env path>"
```

After every run, verify and report:

1. Each new `Week N` tab has every team. In playoff weeks, eliminated or bye teams
   may have no matchup; report how they appear.
2. The sum of starter `applied_total` equals `team_points` for every team and week.
3. There are no duplicate (week, team, player) rows, and CSV week counts match the workbook tabs.
4. Every column appears in the Data Dictionary.
5. Re-running without flags changes nothing (idempotent).

## Season rollover checklist (for example, 2027)

1. Create a new private env file with `ESPN_SEASON_ID=2027` (and the new league ID if
   it changed). Refresh the cookies.
2. Choose a fresh `--output-dir` (or archive the prior season's outputs) so seasons
   don't mix in one workbook.
3. Run `--probe-only` and compare the snapshot with the 2026 baseline. Fix any
   renamed or missing paths before exporting.
4. Run the tests, then run the first export after Week 1 is final.
5. Update `prompts/league_newsletter_prompt.md` with the league name, lineup,
   playoff team count, and playoff weeks. Also update this file's example section.

## Known risks

- ESPN can change the unofficial API at any time; the probe step catches most changes.
- The playoff-week and consolation-bracket structure was untested at handoff.
- The final week may never be marked complete. If so, use
  `--include-current --week-end <final> --force-refresh`.
- Cookies expire. HTTP 401 means the owner needs to copy fresh cookies.
