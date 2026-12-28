# ESPN Fantasy Football API: Schema Map

Captured live from ESPN on 2026-12-18 (season 2026, current scoring period 15, sample completed week 14). ESPN publishes no official schema; this map is **observed**, not guaranteed. It contains field paths, data types, and ESPN's global enumerations only: no league values, names, or credentials.

- Machine-readable version: [`espn_api_schema_map_2026.json`](espn_api_schema_map_2026.json)
- Raw probe output from the exporter: [`espn_api_schema_snapshot_2026.json`](espn_api_schema_snapshot_2026.json)
- Regenerate: run `--probe-only`, then compare (see [AGENTS.md](../AGENTS.md)).

## Contents

1. [Access and authentication](#1-access-and-authentication)
2. [Endpoint catalog](#2-endpoint-catalog)
3. [Object relationship map](#3-object-relationship-map)
4. [Key objects explained](#4-key-objects-explained)
5. [ID lookups and enumerations](#5-id-lookups-and-enumerations)
6. [How the API maps to the workbook](#6-how-the-api-maps-to-the-workbook)
7. [Quirks and gotchas](#7-quirks-and-gotchas)
8. [Appendix: every observed path](#8-appendix-every-observed-path)

## 1. Access and authentication

| Item | Value |
|---|---|
| Base (`{BASE}`) | `https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl` |
| Method | `GET` only (read-only) |
| Auth (private league) | Cookies `espn_s2` and `SWID` on domain `.espn.com`. Missing/expired, so HTTP 401. |
| Headers sent | `Accept: application/json`, browser-like `User-Agent`, `Origin`/`Referer: https://fantasy.espn.com` |
| Views | Repeat `view=` to combine views; the response merges them into one object. |
| `scoringPeriodId` | NFL week number. Scopes rosters/stats/transactions to that week. |
| Errors | 401/403 = auth; 400 = bad filter/param combination; JSON `messages` array = request rejected. |
| Rate limits | Undocumented. The exporter retries 429/5xx with exponential backoff (4 tries). |

## 2. Endpoint catalog

| # | Endpoint | Request | Purpose | Paths observed |
|---|---|---|---|---|
| 1 | **League core** | `GET {BASE}/seasons/{season}/segments/0/leagues/{leagueId}?view=mSettings&view=mTeam&view=mRoster&view=mSchedule&view=mMatchupScore&view=mBoxscore` | Settings, teams/standings, members, current rosters, full season schedule, status/current week. | 388 |
| 2 | **League week (boxscore)** | `GET {BASE}/seasons/{season}/segments/0/leagues/{leagueId}?view=mBoxscore&view=mMatchupScore&view=mScoreboard&view=mRoster&scoringPeriodId={week}` | Per-matchup rosters with player stats for one scoring period. Source of every `Week N` row. | 392 |
| 3 | **Transactions** | `GET {BASE}/seasons/{season}/segments/0/leagues/{leagueId}?view=mTransactions2&scoringPeriodId={week}` | Draft picks, adds, drops, waivers, trades and lineup moves processed in that scoring period. | 63 |
| 4 | **Player info** | `GET {BASE}/seasons/{season}/segments/0/leagues/{leagueId}?view=kona_player_info  + header X-Fantasy-Filter` | Player names/positions/team for player IDs (used to label transaction players). | 109 |
| 5 | **NFL teams & schedule** | `GET {BASE}/seasons/{season}?view=proTeamSchedules_wl` | NFL teams, bye weeks, NFL games by scoring week, and ESPN enum name lists (`typeNames`). | 109 |

`kona_player_info` filter header (chunk at most 50 IDs; adding `limit` or `scoringPeriodId` returns HTTP 400):

```json
X-Fantasy-Filter: {"players": {"filterIds": {"value": [12345, 67890]}}}
```

## 3. Object relationship map

```mermaid
erDiagram
    LEAGUE ||--|| SETTINGS : settings
    LEAGUE ||--|| STATUS : status
    LEAGUE ||--o{ MEMBER : members
    LEAGUE ||--o{ TEAM : teams
    LEAGUE ||--o{ MATCHUP : schedule
    LEAGUE ||--o{ TRANSACTION : transactions
    MEMBER ||--o{ TEAM : "id = owners[]"
    MATCHUP ||--|| MATCHUP_SIDE : home
    MATCHUP ||--o| MATCHUP_SIDE : "away (may be absent for a bye)"
    MATCHUP_SIDE }o--|| TEAM : teamId
    MATCHUP_SIDE ||--o| ROSTER : rosterForCurrentScoringPeriod
    TEAM ||--o| ROSTER : roster
    ROSTER ||--o{ ROSTER_ENTRY : entries
    ROSTER_ENTRY ||--|| PLAYER_POOL_ENTRY : playerPoolEntry
    PLAYER_POOL_ENTRY ||--|| PLAYER : player
    PLAYER ||--o{ STAT_LINE : stats
    PLAYER }o--|| PRO_TEAM : proTeamId
    TRANSACTION ||--o{ TRANSACTION_ITEM : items
    TRANSACTION_ITEM }o--|| PLAYER : playerId
    TRANSACTION_ITEM }o--o| TEAM : "fromTeamId / toTeamId"
    PRO_TEAM ||--o{ PRO_GAME : proGamesByScoringPeriod
    SETTINGS ||--o{ SCORING_ITEM : "scoringSettings.scoringItems"
    SCORING_ITEM }o--o{ STAT_LINE : "statId keys"
```

Join keys: `team.id` = `matchupSide.teamId` = `transactionItem.toTeamId/fromTeamId` = `playerPoolEntry.onTeamId`; `player.id` = `rosterEntry.playerId` = `transactionItem.playerId`; `player.proTeamId` = `proTeams[].id`; `member.id` = `team.owners[]` (SWID-style GUID; the exporter never writes it).

## 4. Key objects explained

### `status` (drives week detection)

| Path | Meaning |
|---|---|
| `status.currentMatchupPeriod` | Current fantasy matchup period (in progress). |
| `status.latestScoringPeriod` | Latest NFL week with data; used as the cutoff when the league is inactive. |
| `status.firstScoringPeriod` / `finalScoringPeriod` | Season week range (final = last playoff week). |
| `status.isActive` | False after the season ends. |
| `scoringPeriodId` (root) | Current NFL week. **Completed-week cutoff = this - 1.** |

### `settings`

| Path | Meaning |
|---|---|
| `settings.name`, `settings.size` | League name, number of teams. |
| `settings.scheduleSettings.matchupPeriodCount` | Regular-season matchup periods (weeks before playoffs). |
| `settings.scheduleSettings.matchupPeriods.{period}` | List of scoring periods (weeks) inside each matchup period. |
| `settings.scheduleSettings.playoffTeamCount`, `playoffSeedingRule`, `playoffReseed`, `playoffMatchupPeriodLength` | Playoff format. |
| `settings.scoringSettings.scoringType` | e.g. `H2H_POINTS`. |
| `settings.scoringSettings.scoringItems[]` | `{statId, points, pointsOverrides{slotId: pts}}`. PPR = statId 53 (receptions) at 1.0. |
| `settings.rosterSettings.lineupSlotCounts.{slotId}` | Starters/bench/IR count per lineup slot (see slot table). |
| `settings.acquisitionSettings` | Waiver type, FAAB budget (`isUsingAcquisitionBudget`), waiver hours/days. |
| `settings.tradeSettings.deadlineDate`, `vetoVotesRequired` | Trade rules (epoch ms). |

### `teams[]`

| Path | Meaning |
|---|---|
| `id`, `name`, `abbrev`, `logo` | Team identity (exporter falls back to `location` + `nickname` if present). |
| `owners[]`, `primaryOwner` | Member GUIDs; join to `members[].id` for `firstName`. |
| `record.overall.{wins,losses,ties,pointsFor,pointsAgainst,percentage,gamesBack,streakLength,streakType}` | Standings. |
| `playoffSeed`, `rankCalculatedFinal`, `rankFinal`, `currentProjectedRank` | Seeding and final ranks. |
| `transactionCounter.{acquisitions,drops,trades,moveToActive,moveToIR}` | Season activity totals. |
| `waiverRank` | Current waiver priority. |
| `valuesByStat.{statId}` | Season stat totals for the team. |
| `roster.entries[]` | Current roster (with `mRoster`). |

### `schedule[]` (matchup)

| Path | Meaning |
|---|---|
| `id`, `matchupPeriodId` | Matchup ID and fantasy week. |
| `playoffTierType` | `NONE` = regular season; `WINNERS_BRACKET` / consolation ladders in playoffs. |
| `winner` | `HOME`, `AWAY`, `TIE`, or `UNDECIDED` (future/in-progress). |
| `home`/`away.teamId`, `totalPoints`, `totalProjectedPoints` | Side scores. `away` can be missing for a playoff bye. |
| `home`/`away.pointsByScoringPeriod.{week}` | Points per NFL week (multi-week playoff rounds). |
| `home`/`away.cumulativeScore.{wins,losses,ties,scoreByStat}` | Object (not a number); flattened by exporter. |
| `home`/`away.tiebreak`, `adjustment` | Tiebreak value, manual commissioner adjustment. |
| `home`/`away.rosterForCurrentScoringPeriod.entries[]` | **Boxscore roster for the requested week** (only on that week's matchups). |
| `home`/`away.rosterForMatchupPeriod.entries[]` | Same, aggregated over the matchup period. |

### Roster entry, player, and stat line

| Path (relative to `entries[]`) | Meaning |
|---|---|
| `playerId`, `lineupSlotId`, `status`, `injuryStatus` | Who, where they were slotted (20 Bench, 21 IR), roster status. |
| `playerPoolEntry.appliedStatTotal` | Fantasy points for the scope requested. |
| `playerPoolEntry.player.{fullName,firstName,lastName,proTeamId,defaultPositionId,eligibleSlots[],injured,injuryStatus,jersey}` | Player profile (NFL player, public info). |
| `...player.stats[]` | One stat line per (season, scoringPeriodId, statSourceId, statSplitTypeId). |
| `...stats[].statSourceId` | **0 = actual, 1 = projected.** |
| `...stats[].statSplitTypeId` | 1 = single week (observed on every weekly boxscore line). Community docs: 0 = season, 2 = rest of season. |
| `...stats[].stats.{statId}` | Raw NFL stat values (yards, receptions, ...). |
| `...stats[].appliedStats.{statId}` | Fantasy points earned per stat under league scoring. |
| `...stats[].appliedTotal`, `appliedTotalCeiling` | Total fantasy points (and projected ceiling). |
| `...stats[].variance.{statId}` | Projection variance per stat (projections only). |

### `transactions[]`

| Path | Meaning |
|---|---|
| `type` | Observed: `DRAFT`, `FREEAGENT`, `WAIVER`, `ROSTER` (lineup changes), `FUTURE_ROSTER`, trade types (see enum). |
| `status` | Keep `EXECUTED`; ignore `CANCELED`/`FAILED_*`. |
| `teamId`, `scoringPeriodId`, `processDate`, `proposedDate` | Who and when (epoch ms). |
| `bidAmount` | FAAB bid (0 when FAAB is off). |
| `items[].{type,playerId,fromTeamId,toTeamId,fromLineupSlotId,toLineupSlotId,overallPickNumber}` | Moves; item `type` is `ADD`, `DROP`, `TRADE`, `DRAFT`, `LINEUP`. Team ID 0 = free-agent pool. |
| `memberId` | Member GUID: never exported. |

### `settings.proTeams[]` (NFL)

| Path | Meaning |
|---|---|
| `id`, `abbrev`, `location`, `name`, `byeWeek` | NFL team identity and bye week (`id` 0 = free agent). |
| `proGamesByScoringPeriod.{week}[]` | `{id, date (epoch ms), homeProTeamId, awayProTeamId, statsOfficial, scoringPeriodId}`. |

## 5. ID lookups and enumerations

### Position IDs (`defaultPositionId`)

| ID | Position |
|---|---|
| 0 | Unknown |
| 1 | QB |
| 2 | RB |
| 3 | WR |
| 4 | TE |
| 5 | K |
| 16 | D/ST |

### Lineup slot IDs (`lineupSlotId`, `eligibleSlots[]`, `lineupSlotCounts` keys)

| ID | Slot | ID | Slot |
|---|---|---|---|
| 0 | QB | 13 | S |
| 1 | TQB | 14 | DB |
| 2 | RB | 15 | DP |
| 3 | RB/WR | 16 | D/ST |
| 4 | WR | 17 | K |
| 5 | WR/TE | 18 | P |
| 6 | TE | 19 | HC |
| 7 | OP | 20 | Bench |
| 8 | DT | 21 | IR |
| 9 | DE | 22 | Unknown |
| 10 | LB | 23 | FLEX |
| 11 | DL | 24 | EDR |
| 12 | CB |  |  |

Starters are every slot except 20 (Bench) and 21 (IR).

### Common NFL stat IDs (`stats` / `appliedStats` keys)

ESPN does not publish stat names. The IDs below are community-documented and are consistent with the point values observed in this league's `scoringItems` (e.g. 53 = 1.0 PPR, 24 = 0.1/yd, 25/43 = 6). Leagues also score yardage-bucket and D/ST tier stat IDs not listed here; every stat ID is exported as-is (`raw_stat_{id}_*`, `league_points_{id}_*`), and `scoringItems[].points` gives its value.

| ID | Stat | ID | Stat |
|---|---|---|---|
| 3 | Passing yards | 43 | Receiving TDs |
| 4 | Passing TDs | 44 | 2-pt receiving |
| 19 | 2-pt pass | 53 | Receptions (PPR) |
| 20 | Interceptions thrown | 58 | Targets |
| 24 | Rushing yards | 72 | Fumbles lost |
| 25 | Rushing TDs | 101 | Kickoff return TD |
| 26 | 2-pt rush | 102 | Punt return TD |
| 42 | Receiving yards | 120 | D/ST points allowed |

### ESPN enumerations (from `proTeamSchedules_wl` > `settings.typeNames`)

| Enum | Values |
|---|---|
| `playoffTierTypes` | `WINNERS_BRACKET`, `WINNERS_CONSOLATION_LADDER`, `LOSERS_CONSOLATION_LADDER`, `NONE` |
| `winnerTypes` | `HOME`, `AWAY`, `TIE`, `UNDECIDED` |
| `transactionTypes` | `TRADE_DECLINE`, `TRADE_PROPOSAL`, `TRADE_ACCEPT`, `TRADE_UPHOLD`, `TRADE_VETO`, `WAIVER_ERROR`, `TRADE_ERROR`, `WAIVER`, `ROSTER`, `FUTURE_ROSTER`, `RETRO_ROSTER`, `FREEAGENT`, `DRAFT` |
| `transactionStatusTypes` | `FAILED_UNKNOWN`, `PENDING`, `EXECUTED`, `CANCELED`, `FAILED_POSITIONLIMIT`, `FAILED_TRADELOCK`, `FAILED_NOTCLEAREDWAIVERS`, `FAILED_ROSTERLOCK`, `FAILED_LINEUPLOCK`, `FAILED_TRADELIMIT`, `FAILED_ACQUISITIONLIMIT`, `FAILED_SLOTLIMIT`, `FAILED_INELIGIBLESLOT`, `FAILED_IRSLOT`, `FAILED_ROSTERLIMIT`, `FAILED_INVALIDPLAYERSOURCE`, `FAILED_TRANSVALIDATIONFAILED`, `FAILED_NOPERMISSION`, `FAILED_INVALIDROSTER`, `FAILED_CANCELTRANSACTION`, `FAILED_CANCELACCEPTEDTRADE`, `FAILED_UNDROPPABLEPLAYER`, `FAILED_BADUNIVERSE`, `FAILED_PLAYERALREADYDROPPED`, `FAILED_TRADEPLAYERTOIR`, `FAILED_DROPRESERVEDPLAYER`, `FAILED_MATCHUPACQUISITIONLIMIT`, `FAILED_AUCTIONBUDGETEXCEEDED`, `FAILED_PLAYERNOTONROSTER`, `FAILED_MINIMUMBID`, `FAILED_INVALID_FORMAT`, `FAILED_TRANSACTIONLOCKED`, `FAILED_TRADE_RESERVED`, `FAILED_PLAYERNOTINPLAYOFFS` |
| `moveTypes` | `NONE`, `LINEUP`, `ADD`, `DROP`, `TRADE`, `DRAFT`, `UNDRAFT`, `DRAFT_TRADE`, `ACQUISITION_BUDGET_TRADE`, `FUTURE_DRAFT_TRADE` |
| `acquisitionTypes` | `FREEAGENCY`, `WAIVERS_TRADITIONAL`, `WAIVERS_CONTINUOUS` |
| `injuryStatusTypes` | `ACTIVE`, `PROBABLE`, `QUESTIONABLE`, `DOUBTFUL`, `OUT`, `INJURY_RESERVE`, `DAY_TO_DAY`, `FIFTEEN_DAY_DL`, `SIXTY_DAY_DL`, `SEVEN_DAY_DL`, `TEN_DAY_DL`, `BEREAVEMENT`, `PATERNITY`, `SUSPENSION`, `RESERVE_RETIRED` |
| `playerStatusTypes` | `FREEAGENT`, `ONTEAM`, `WAIVERS` |
| `rosterStatusTypes` | `NORMAL`, `FUTURE_ADD`, `FUTURE_DROP`, `TRADE_RESERVED` |
| `scoringTypes` | `ROTO`, `H2H_POINTS`, `H2H_CATEGORY`, `H2H_MOST_CATEGORIES`, `TOTAL_SEASON_POINTS`, `WEEKLY_ALL_PLAY_POINTS`, `WEEKLY_ALL_PLAY_CATEGORY` |
| `recordSeedingRuleTypes` | `UNKNOWN`, `H2H_RECORD`, `TOTAL_POINTS_SCORED`, `INTRA_DIVISION_RECORD`, `TOTAL_POINTS_AGAINST`, `RAW_STAT` |
| `matchupTieRuleTypes` | `NONE`, `HOME_TEAM_WINS`, `SLOT_POINTS`, `STAT_POINTS`, `HIGHEST_PLAYOFF_SEED` |

All 32 enum lists are in the JSON version.

## 6. How the API maps to the workbook

| Workbook tab | Source endpoint and path |
|---|---|
| `Week N` | League week > `schedule[]` (matchup period of week N) > `home`/`away` > `rosterForCurrentScoringPeriod.entries[]`; one row per entry. Stats from `player.stats[]` where `scoringPeriodId = N`. |
| `League Settings` | League core > `settings.*`, `status.*`. |
| `Teams` | League core > `teams[]` + `members[].firstName` via `owners[]`. |
| `Schedule` | League core > `schedule[]`. Status Final/In progress/Upcoming from `winner` and current period. |
| `Transactions` | Transactions (each week 1..current) > `transactions[]` where `status = EXECUTED`, items except `LINEUP`; names via Player info. |
| `NFL Teams` / `NFL Schedule` | NFL teams & schedule > `settings.proTeams[]`. |
| Data Dictionary | Exporter field definitions + dynamic stat-ID columns. |

## 7. Quirks and gotchas

1. **No official contract.** Fields appear/disappear by view combination and season phase. Always run `--probe-only` first each season.
2. **Boxscore rosters only exist on the requested week's matchups.** Other `schedule[]` items in the same response have no `rosterFor*` keys. (The exporter's snapshot samples the first 25 list items, so its raw snapshot does not show these paths; this map does.)
3. **Never infer completed weeks from `schedule[]`**: it includes all future matchups with `winner = UNDECIDED`.
4. **Week 0** is preseason; ignore it.
5. `cumulativeScore` and (in some phases) `tiebreak` are objects, not numbers: flatten them.
6. `scoringPeriodId` changes what `teams[].roster` returns (roster as of that week).
7. Playoff matchups can span multiple scoring periods; use `pointsByScoringPeriod.{week}` for one week's score. Bye teams may have no `away` side, and eliminated teams may have no matchup.
8. Map keys are numbers or timestamps (`stats.{statId}`, `matchupPeriods.{period}`, `waiverProcessStatus.{timestamp}`); paths below collapse them to `{id}` / `{timestamp}`.
9. `kona_player_info` returns 400 when combined with `limit` or `scoringPeriodId`; send IDs through `X-Fantasy-Filter` instead.
10. Personal data present in responses (`members[].firstName/lastName/id`, `transactions[].memberId`) must not be exported beyond first names.
11. All dates are epoch **milliseconds** (UTC).

## 8. Appendix: every observed path

`[]` = list item, `{id}` = numeric map key, `{timestamp}` = date map key, `null` = observed as null.

<details><summary><b>League core</b> (388 paths)</summary>

| Path | Type |
|---|---|
| `$` | dict |
| `$.draftDetail` | dict |
| `$.draftDetail.drafted` | bool |
| `$.draftDetail.inProgress` | bool |
| `$.gameId` | int |
| `$.id` | int |
| `$.members` | list |
| `$.members[]` | dict |
| `$.members[].displayName` | str |
| `$.members[].firstName` | str |
| `$.members[].id` | str |
| `$.members[].lastName` | str |
| `$.members[].notificationSettings` | list |
| `$.members[].notificationSettings[]` | dict |
| `$.members[].notificationSettings[].enabled` | bool |
| `$.members[].notificationSettings[].forId` | int |
| `$.members[].notificationSettings[].id` | str |
| `$.members[].notificationSettings[].type` | str |
| `$.schedule` | list |
| `$.schedule[]` | dict |
| `$.schedule[].away` | dict |
| `$.schedule[].away.adjustment` | float |
| `$.schedule[].away.cumulativeScore` | dict |
| `$.schedule[].away.cumulativeScore.losses` | int |
| `$.schedule[].away.cumulativeScore.scoreByStat` | dict |
| `$.schedule[].away.cumulativeScore.scoreByStat.{id}` | dict |
| `$.schedule[].away.cumulativeScore.scoreByStat.{id}.ineligible` | bool |
| `$.schedule[].away.cumulativeScore.scoreByStat.{id}.rank` | float |
| `$.schedule[].away.cumulativeScore.scoreByStat.{id}.result` | null |
| `$.schedule[].away.cumulativeScore.scoreByStat.{id}.score` | float |
| `$.schedule[].away.cumulativeScore.statBySlot` | null |
| `$.schedule[].away.cumulativeScore.ties` | int |
| `$.schedule[].away.cumulativeScore.wins` | int |
| `$.schedule[].away.eliminationMatchupPeriod` | int |
| `$.schedule[].away.pointsByScoringPeriod` | dict |
| `$.schedule[].away.pointsByScoringPeriod.{id}` | float |
| `$.schedule[].away.teamId` | int |
| `$.schedule[].away.tiebreak` | float |
| `$.schedule[].away.totalPoints` | float |
| `$.schedule[].home` | dict |
| `$.schedule[].home.adjustment` | float |
| `$.schedule[].home.cumulativeScore` | dict |
| `$.schedule[].home.cumulativeScore.losses` | int |
| `$.schedule[].home.cumulativeScore.scoreByStat` | dict |
| `$.schedule[].home.cumulativeScore.scoreByStat.{id}` | dict |
| `$.schedule[].home.cumulativeScore.scoreByStat.{id}.ineligible` | bool |
| `$.schedule[].home.cumulativeScore.scoreByStat.{id}.rank` | float |
| `$.schedule[].home.cumulativeScore.scoreByStat.{id}.result` | null |
| `$.schedule[].home.cumulativeScore.scoreByStat.{id}.score` | float |
| `$.schedule[].home.cumulativeScore.statBySlot` | null |
| `$.schedule[].home.cumulativeScore.ties` | int |
| `$.schedule[].home.cumulativeScore.wins` | int |
| `$.schedule[].home.eliminationMatchupPeriod` | int |
| `$.schedule[].home.pointsByScoringPeriod` | dict |
| `$.schedule[].home.pointsByScoringPeriod.{id}` | float |
| `$.schedule[].home.teamId` | int |
| `$.schedule[].home.tiebreak` | float |
| `$.schedule[].home.totalPoints` | float |
| `$.schedule[].id` | int |
| `$.schedule[].matchupPeriodId` | int |
| `$.schedule[].playoffTierType` | str |
| `$.schedule[].winner` | str |
| `$.scoringPeriodId` | int |
| `$.seasonId` | int |
| `$.segmentId` | int |
| `$.settings` | dict |
| `$.settings.acquisitionSettings` | dict |
| `$.settings.acquisitionSettings.acquisitionBudget` | int |
| `$.settings.acquisitionSettings.acquisitionLimit` | int |
| `$.settings.acquisitionSettings.acquisitionType` | str |
| `$.settings.acquisitionSettings.finalPlaceTransactionEligible` | int |
| `$.settings.acquisitionSettings.isUsingAcquisitionBudget` | bool |
| `$.settings.acquisitionSettings.matchupAcquisitionLimit` | float |
| `$.settings.acquisitionSettings.matchupLimitPerScoringPeriod` | bool |
| `$.settings.acquisitionSettings.minimumBid` | int |
| `$.settings.acquisitionSettings.transactionLockingEnabled` | bool |
| `$.settings.acquisitionSettings.waiverHours` | int |
| `$.settings.acquisitionSettings.waiverOrderReset` | bool |
| `$.settings.acquisitionSettings.waiverProcessDays` | list |
| `$.settings.acquisitionSettings.waiverProcessDays[]` | str |
| `$.settings.acquisitionSettings.waiverProcessHour` | int |
| `$.settings.draftSettings` | dict |
| `$.settings.draftSettings.auctionBudget` | int |
| `$.settings.draftSettings.availableDate` | int |
| `$.settings.draftSettings.date` | int |
| `$.settings.draftSettings.isTradingEnabled` | bool |
| `$.settings.draftSettings.keeperCount` | int |
| `$.settings.draftSettings.keeperCountFuture` | int |
| `$.settings.draftSettings.keeperOrderType` | str |
| `$.settings.draftSettings.leagueSubType` | str |
| `$.settings.draftSettings.orderType` | str |
| `$.settings.draftSettings.pickOrder` | list |
| `$.settings.draftSettings.pickOrder[]` | int |
| `$.settings.draftSettings.timePerSelection` | int |
| `$.settings.draftSettings.type` | str |
| `$.settings.financeSettings` | dict |
| `$.settings.financeSettings.entryFee` | float |
| `$.settings.financeSettings.miscFee` | float |
| `$.settings.financeSettings.perLoss` | float |
| `$.settings.financeSettings.perTrade` | float |
| `$.settings.financeSettings.playerAcquisition` | float |
| `$.settings.financeSettings.playerDrop` | float |
| `$.settings.financeSettings.playerMoveToActive` | float |
| `$.settings.financeSettings.playerMoveToIR` | float |
| `$.settings.isAutoReactivate` | bool |
| `$.settings.isCustomizable` | bool |
| `$.settings.isPublic` | bool |
| `$.settings.name` | str |
| `$.settings.restrictionType` | str |
| `$.settings.rosterSettings` | dict |
| `$.settings.rosterSettings.autoPilotTypeSupported` | str |
| `$.settings.rosterSettings.isBenchUnlimited` | bool |
| `$.settings.rosterSettings.isUsingUndroppableList` | bool |
| `$.settings.rosterSettings.lineupLocktimeType` | str |
| `$.settings.rosterSettings.lineupSlotCounts` | dict |
| `$.settings.rosterSettings.lineupSlotCounts.{id}` | int |
| `$.settings.rosterSettings.lineupSlotStatLimits` | dict |
| `$.settings.rosterSettings.moveLimit` | int |
| `$.settings.rosterSettings.positionLimits` | dict |
| `$.settings.rosterSettings.positionLimits.{id}` | int |
| `$.settings.rosterSettings.rosterLocktimeType` | str |
| `$.settings.rosterSettings.universeIds` | list |
| `$.settings.rosterSettings.universeIds[]` | int |
| `$.settings.scheduleSettings` | dict |
| `$.settings.scheduleSettings.consolationLadderDisabled` | bool |
| `$.settings.scheduleSettings.divisions` | list |
| `$.settings.scheduleSettings.divisions[]` | dict |
| `$.settings.scheduleSettings.divisions[].id` | int |
| `$.settings.scheduleSettings.divisions[].name` | str |
| `$.settings.scheduleSettings.divisions[].size` | int |
| `$.settings.scheduleSettings.matchupPeriodCount` | int |
| `$.settings.scheduleSettings.matchupPeriodLength` | int |
| `$.settings.scheduleSettings.matchupPeriods` | dict |
| `$.settings.scheduleSettings.matchupPeriods.{id}` | list |
| `$.settings.scheduleSettings.matchupPeriods.{id}[]` | int |
| `$.settings.scheduleSettings.periodTypeId` | int |
| `$.settings.scheduleSettings.playoffMatchupPeriodLength` | int |
| `$.settings.scheduleSettings.playoffMatchupPeriodLengthByRound` | dict |
| `$.settings.scheduleSettings.playoffReseed` | bool |
| `$.settings.scheduleSettings.playoffSeedingRule` | str |
| `$.settings.scheduleSettings.playoffSeedingRuleBy` | int |
| `$.settings.scheduleSettings.playoffTeamCount` | int |
| `$.settings.scheduleSettings.proSeasonType` | str |
| `$.settings.scheduleSettings.variablePlayoffMatchupPeriodLength` | bool |
| `$.settings.scoringSettings` | dict |
| `$.settings.scoringSettings.allowOutOfPositionScoring` | bool |
| `$.settings.scoringSettings.homeTeamBonus` | int |
| `$.settings.scoringSettings.matchupTieRule` | str |
| `$.settings.scoringSettings.matchupTieRuleBy` | int |
| `$.settings.scoringSettings.playerRankType` | str |
| `$.settings.scoringSettings.playoffHomeTeamBonus` | int |
| `$.settings.scoringSettings.playoffMatchupTieRule` | str |
| `$.settings.scoringSettings.playoffMatchupTieRuleBy` | int |
| `$.settings.scoringSettings.scoringItems` | list |
| `$.settings.scoringSettings.scoringItems[]` | dict |
| `$.settings.scoringSettings.scoringItems[].isReverseItem` | bool |
| `$.settings.scoringSettings.scoringItems[].leagueRanking` | float |
| `$.settings.scoringSettings.scoringItems[].leagueTotal` | float |
| `$.settings.scoringSettings.scoringItems[].points` | float |
| `$.settings.scoringSettings.scoringItems[].pointsOverrides` | dict |
| `$.settings.scoringSettings.scoringItems[].pointsOverrides.{id}` | float |
| `$.settings.scoringSettings.scoringItems[].statId` | int |
| `$.settings.scoringSettings.scoringType` | str |
| `$.settings.size` | int |
| `$.settings.tradeSettings` | dict |
| `$.settings.tradeSettings.allowOutOfUniverse` | bool |
| `$.settings.tradeSettings.deadlineDate` | int |
| `$.settings.tradeSettings.max` | int |
| `$.settings.tradeSettings.revisionHours` | int |
| `$.settings.tradeSettings.vetoVotesRequired` | int |
| `$.status` | dict |
| `$.status.activatedDate` | int |
| `$.status.createdAsLeagueType` | int |
| `$.status.currentLeagueType` | int |
| `$.status.currentMatchupPeriod` | int |
| `$.status.finalScoringPeriod` | int |
| `$.status.firstScoringPeriod` | int |
| `$.status.isActive` | bool |
| `$.status.isExpired` | bool |
| `$.status.isFull` | bool |
| `$.status.isPlayoffMatchupEdited` | bool |
| `$.status.isToBeDeleted` | bool |
| `$.status.isViewable` | bool |
| `$.status.isWaiverOrderEdited` | bool |
| `$.status.latestScoringPeriod` | int |
| `$.status.previousSeasons` | list |
| `$.status.previousSeasons[]` | int |
| `$.status.standingsUpdateDate` | int |
| `$.status.teamsJoined` | int |
| `$.status.transactionScoringPeriod` | int |
| `$.status.waiverLastExecutionDate` | int |
| `$.status.waiverProcessStatus` | dict |
| `$.status.waiverProcessStatus.{timestamp}` | int |
| `$.teams` | list |
| `$.teams[]` | dict |
| `$.teams[].abbrev` | str |
| `$.teams[].currentProjectedRank` | int |
| `$.teams[].divisionId` | int |
| `$.teams[].draftDayProjectedRank` | int |
| `$.teams[].draftStrategy` | dict |
| `$.teams[].draftStrategy.futureKeeperPlayerIds` | list |
| `$.teams[].draftStrategy.keeperPlayerIds` | list |
| `$.teams[].eliminated` | bool |
| `$.teams[].eliminationMatchupPeriod` | int |
| `$.teams[].id` | int |
| `$.teams[].isActive` | bool |
| `$.teams[].isTransactionLocked` | bool |
| `$.teams[].logo` | str |
| `$.teams[].logoType` | str |
| `$.teams[].name` | str |
| `$.teams[].owners` | list |
| `$.teams[].owners[]` | str |
| `$.teams[].playoffSeed` | int |
| `$.teams[].points` | float |
| `$.teams[].pointsAdjusted` | float |
| `$.teams[].pointsDelta` | float |
| `$.teams[].primaryOwner` | str |
| `$.teams[].rankCalculatedFinal` | int |
| `$.teams[].rankFinal` | int |
| `$.teams[].record` | dict |
| `$.teams[].record.away` | dict |
| `$.teams[].record.away.gamesBack` | float |
| `$.teams[].record.away.losses` | int |
| `$.teams[].record.away.percentage` | float |
| `$.teams[].record.away.pointsAgainst` | float |
| `$.teams[].record.away.pointsFor` | float |
| `$.teams[].record.away.streakLength` | int |
| `$.teams[].record.away.streakType` | str |
| `$.teams[].record.away.ties` | int |
| `$.teams[].record.away.wins` | int |
| `$.teams[].record.division` | dict |
| `$.teams[].record.division.gamesBack` | float |
| `$.teams[].record.division.losses` | int |
| `$.teams[].record.division.percentage` | float |
| `$.teams[].record.division.pointsAgainst` | float |
| `$.teams[].record.division.pointsFor` | float |
| `$.teams[].record.division.streakLength` | int |
| `$.teams[].record.division.streakType` | str |
| `$.teams[].record.division.ties` | int |
| `$.teams[].record.division.wins` | int |
| `$.teams[].record.home` | dict |
| `$.teams[].record.home.gamesBack` | float |
| `$.teams[].record.home.losses` | int |
| `$.teams[].record.home.percentage` | float |
| `$.teams[].record.home.pointsAgainst` | float |
| `$.teams[].record.home.pointsFor` | float |
| `$.teams[].record.home.streakLength` | int |
| `$.teams[].record.home.streakType` | str |
| `$.teams[].record.home.ties` | int |
| `$.teams[].record.home.wins` | int |
| `$.teams[].record.overall` | dict |
| `$.teams[].record.overall.gamesBack` | float |
| `$.teams[].record.overall.losses` | int |
| `$.teams[].record.overall.percentage` | float |
| `$.teams[].record.overall.pointsAgainst` | float |
| `$.teams[].record.overall.pointsFor` | float |
| `$.teams[].record.overall.streakLength` | int |
| `$.teams[].record.overall.streakType` | str |
| `$.teams[].record.overall.ties` | int |
| `$.teams[].record.overall.wins` | int |
| `$.teams[].roster` | dict |
| `$.teams[].roster.appliedStatTotal` | float |
| `$.teams[].roster.entries` | list |
| `$.teams[].roster.entries[]` | dict |
| `$.teams[].roster.entries[].acquisitionDate` | int |
| `$.teams[].roster.entries[].acquisitionType` | str |
| `$.teams[].roster.entries[].injuryStatus` | str |
| `$.teams[].roster.entries[].lineupSlotId` | int |
| `$.teams[].roster.entries[].pendingTransactionIds` | null |
| `$.teams[].roster.entries[].playerId` | int |
| `$.teams[].roster.entries[].playerPoolEntry` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.appliedStatTotal` | float |
| `$.teams[].roster.entries[].playerPoolEntry.id` | int |
| `$.teams[].roster.entries[].playerPoolEntry.keeperValue` | int |
| `$.teams[].roster.entries[].playerPoolEntry.keeperValueFuture` | int |
| `$.teams[].roster.entries[].playerPoolEntry.lineupLocked` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.onTeamId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.active` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.player.defaultPositionId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.ELIMINATION` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.ELIMINATION.auctionValue` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.ELIMINATION.published` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.ELIMINATION.rank` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.ELIMINATION.rankSourceId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.ELIMINATION.rankType` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.ELIMINATION.slotId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.PPR` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.PPR.auctionValue` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.PPR.published` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.PPR.rank` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.PPR.rankSourceId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.PPR.rankType` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.PPR.slotId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.STANDARD` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.STANDARD.auctionValue` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.STANDARD.published` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.STANDARD.rank` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.STANDARD.rankSourceId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.STANDARD.rankType` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.STANDARD.slotId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.SUPERFLEX` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.SUPERFLEX.auctionValue` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.SUPERFLEX.published` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.SUPERFLEX.rank` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.SUPERFLEX.rankSourceId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.SUPERFLEX.rankType` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.SUPERFLEX.slotId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.droppable` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.player.eligibleSlots` | list |
| `$.teams[].roster.entries[].playerPoolEntry.player.eligibleSlots[]` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.firstName` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.fullName` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.id` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.injured` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.player.injuryStatus` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.lastName` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.lastNewsDate` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.lastVideoDate` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.outlooks` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.outlooks.outlooksByWeek` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.outlooks.outlooksByWeek.{id}` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.ownership` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.ownership.auctionValueAverage` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.ownership.averageDraftPosition` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.ownership.percentChange` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.ownership.percentOwned` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.ownership.percentStarted` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.proTeamId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings.{id}` | list |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings.{id}[]` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings.{id}[].auctionValue` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings.{id}[].averageRank` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings.{id}[].published` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings.{id}[].rank` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings.{id}[].rankSourceId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings.{id}[].rankType` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings.{id}[].slotId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.seasonOutlook` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats` | list |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[]` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].appliedAverage` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].appliedStats` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].appliedStats.{id}` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].appliedTotal` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].appliedTotalCeiling` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].externalId` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].id` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].proTeamId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].scoringPeriodId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].seasonId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].statSourceId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].statSplitTypeId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].stats` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].stats.{id}` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].variance` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].variance.{id}` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.universeId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.ratings` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.ratings.{id}` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.ratings.{id}.positionalRanking` | int |
| `$.teams[].roster.entries[].playerPoolEntry.ratings.{id}.totalRanking` | int |
| `$.teams[].roster.entries[].playerPoolEntry.ratings.{id}.totalRating` | float |
| `$.teams[].roster.entries[].playerPoolEntry.rosterLocked` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.status` | str |
| `$.teams[].roster.entries[].playerPoolEntry.tradeLocked` | bool |
| `$.teams[].roster.entries[].status` | str |
| `$.teams[].roster.tradeReservedEntries` | int |
| `$.teams[].tradeBlock` | dict |
| `$.teams[].transactionCounter` | dict |
| `$.teams[].transactionCounter.acquisitionBudgetSpent` | int |
| `$.teams[].transactionCounter.acquisitions` | int |
| `$.teams[].transactionCounter.drops` | int |
| `$.teams[].transactionCounter.matchupAcquisitionTotals` | dict |
| `$.teams[].transactionCounter.matchupAcquisitionTotals.{id}` | int |
| `$.teams[].transactionCounter.misc` | int |
| `$.teams[].transactionCounter.moveToActive` | int |
| `$.teams[].transactionCounter.moveToIR` | int |
| `$.teams[].transactionCounter.paid` | float |
| `$.teams[].transactionCounter.teamCharges` | float |
| `$.teams[].transactionCounter.trades` | int |
| `$.teams[].valuesByStat` | dict |
| `$.teams[].valuesByStat.{id}` | float |
| `$.teams[].waiverRank` | int |
| `$.teams[].watchList` | list |
| `$.teams[].watchList[]` | int |

</details>

<details><summary><b>League week (boxscore)</b> (392 paths)</summary>

| Path | Type |
|---|---|
| `$` | dict |
| `$.draftDetail` | dict |
| `$.draftDetail.drafted` | bool |
| `$.draftDetail.inProgress` | bool |
| `$.gameId` | int |
| `$.id` | int |
| `$.schedule` | list |
| `$.schedule[]` | dict |
| `$.schedule[].away` | dict |
| `$.schedule[].away.adjustment` | float |
| `$.schedule[].away.cumulativeScore` | dict |
| `$.schedule[].away.cumulativeScore.losses` | int |
| `$.schedule[].away.cumulativeScore.scoreByStat` | dict |
| `$.schedule[].away.cumulativeScore.scoreByStat.{id}` | dict |
| `$.schedule[].away.cumulativeScore.scoreByStat.{id}.ineligible` | bool |
| `$.schedule[].away.cumulativeScore.scoreByStat.{id}.rank` | float |
| `$.schedule[].away.cumulativeScore.scoreByStat.{id}.result` | null |
| `$.schedule[].away.cumulativeScore.scoreByStat.{id}.score` | float |
| `$.schedule[].away.cumulativeScore.statBySlot` | null |
| `$.schedule[].away.cumulativeScore.ties` | int |
| `$.schedule[].away.cumulativeScore.wins` | int |
| `$.schedule[].away.eliminationMatchupPeriod` | int |
| `$.schedule[].away.pointsByScoringPeriod` | dict |
| `$.schedule[].away.pointsByScoringPeriod.{id}` | float |
| `$.schedule[].away.rosterForCurrentScoringPeriod` | dict |
| `$.schedule[].away.rosterForCurrentScoringPeriod.appliedStatTotal` | float |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries` | list |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[]` | dict |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].injuryStatus` | str |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].lineupSlotId` | int |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerId` | int |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry` | dict |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.appliedStatTotal` | float |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.id` | int |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.onTeamId` | int |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player` | dict |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.active` | bool |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.defaultPositionId` | int |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.eligibleSlots` | list |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.eligibleSlots[]` | int |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.firstName` | str |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.fullName` | str |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.id` | int |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.injured` | bool |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.injuryStatus` | str |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.jersey` | str |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.lastName` | str |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.proTeamId` | int |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats` | list |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[]` | dict |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].appliedStats` | dict |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].appliedStats.{id}` | float |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].appliedTotal` | float |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].appliedTotalCeiling` | float |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].externalId` | str |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].id` | str |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].lastUpdateInfo` | dict |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].proTeamId` | int |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].scoringPeriodId` | int |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].seasonId` | int |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].statSourceId` | int |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].statSplitTypeId` | int |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].stats` | dict |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].stats.{id}` | float |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].variance` | dict |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].variance.{id}` | float |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.universeId` | int |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.status` | str |
| `$.schedule[].away.rosterForCurrentScoringPeriod.entries[].status` | str |
| `$.schedule[].away.rosterForMatchupPeriod` | dict |
| `$.schedule[].away.rosterForMatchupPeriod.appliedStatTotal` | float |
| `$.schedule[].away.rosterForMatchupPeriod.entries` | list |
| `$.schedule[].away.rosterForMatchupPeriod.entries[]` | dict |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].injuryStatus` | str |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].lineupSlotId` | int |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerId` | int |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry` | dict |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.appliedStatTotal` | float |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.id` | int |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.onTeamId` | int |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player` | dict |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.active` | bool |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.defaultPositionId` | int |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.eligibleSlots` | list |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.eligibleSlots[]` | int |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.firstName` | str |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.fullName` | str |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.id` | int |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.injured` | bool |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.injuryStatus` | str |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.jersey` | str |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.lastName` | str |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.proTeamId` | int |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats` | list |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[]` | dict |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].appliedStats` | dict |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].appliedStats.{id}` | float |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].appliedTotal` | float |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].id` | str |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].proTeamId` | int |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].scoringPeriodId` | int |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].seasonId` | int |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].statSourceId` | int |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].statSplitTypeId` | int |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].stats` | dict |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].stats.{id}` | float |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.player.universeId` | int |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].playerPoolEntry.status` | str |
| `$.schedule[].away.rosterForMatchupPeriod.entries[].status` | str |
| `$.schedule[].away.teamId` | int |
| `$.schedule[].away.tiebreak` | float |
| `$.schedule[].away.totalPoints` | float |
| `$.schedule[].away.totalProjectedPoints` | float |
| `$.schedule[].home` | dict |
| `$.schedule[].home.adjustment` | float |
| `$.schedule[].home.cumulativeScore` | dict |
| `$.schedule[].home.cumulativeScore.losses` | int |
| `$.schedule[].home.cumulativeScore.scoreByStat` | dict |
| `$.schedule[].home.cumulativeScore.scoreByStat.{id}` | dict |
| `$.schedule[].home.cumulativeScore.scoreByStat.{id}.ineligible` | bool |
| `$.schedule[].home.cumulativeScore.scoreByStat.{id}.rank` | float |
| `$.schedule[].home.cumulativeScore.scoreByStat.{id}.result` | null |
| `$.schedule[].home.cumulativeScore.scoreByStat.{id}.score` | float |
| `$.schedule[].home.cumulativeScore.statBySlot` | null |
| `$.schedule[].home.cumulativeScore.ties` | int |
| `$.schedule[].home.cumulativeScore.wins` | int |
| `$.schedule[].home.eliminationMatchupPeriod` | int |
| `$.schedule[].home.pointsByScoringPeriod` | dict |
| `$.schedule[].home.pointsByScoringPeriod.{id}` | float |
| `$.schedule[].home.rosterForCurrentScoringPeriod` | dict |
| `$.schedule[].home.rosterForCurrentScoringPeriod.appliedStatTotal` | float |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries` | list |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[]` | dict |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].injuryStatus` | str |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].lineupSlotId` | int |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerId` | int |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry` | dict |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.appliedStatTotal` | float |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.id` | int |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.onTeamId` | int |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player` | dict |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.active` | bool |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.defaultPositionId` | int |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.eligibleSlots` | list |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.eligibleSlots[]` | int |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.firstName` | str |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.fullName` | str |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.id` | int |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.injured` | bool |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.injuryStatus` | str |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.jersey` | str |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.lastName` | str |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.proTeamId` | int |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats` | list |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[]` | dict |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].appliedStats` | dict |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].appliedStats.{id}` | float |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].appliedTotal` | float |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].appliedTotalCeiling` | float |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].externalId` | str |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].id` | str |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].lastUpdateInfo` | dict |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].proTeamId` | int |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].scoringPeriodId` | int |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].seasonId` | int |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].statSourceId` | int |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].statSplitTypeId` | int |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].stats` | dict |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].stats.{id}` | float |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].variance` | dict |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.stats[].variance.{id}` | float |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.player.universeId` | int |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].playerPoolEntry.status` | str |
| `$.schedule[].home.rosterForCurrentScoringPeriod.entries[].status` | str |
| `$.schedule[].home.rosterForMatchupPeriod` | dict |
| `$.schedule[].home.rosterForMatchupPeriod.appliedStatTotal` | float |
| `$.schedule[].home.rosterForMatchupPeriod.entries` | list |
| `$.schedule[].home.rosterForMatchupPeriod.entries[]` | dict |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].injuryStatus` | str |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].lineupSlotId` | int |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerId` | int |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry` | dict |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.appliedStatTotal` | float |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.id` | int |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.onTeamId` | int |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player` | dict |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.active` | bool |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.defaultPositionId` | int |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.eligibleSlots` | list |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.eligibleSlots[]` | int |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.firstName` | str |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.fullName` | str |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.id` | int |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.injured` | bool |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.injuryStatus` | str |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.jersey` | str |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.lastName` | str |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.proTeamId` | int |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats` | list |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[]` | dict |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].appliedStats` | dict |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].appliedStats.{id}` | float |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].appliedTotal` | float |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].id` | str |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].proTeamId` | int |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].scoringPeriodId` | int |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].seasonId` | int |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].statSourceId` | int |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].statSplitTypeId` | int |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].stats` | dict |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.stats[].stats.{id}` | float |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.player.universeId` | int |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].playerPoolEntry.status` | str |
| `$.schedule[].home.rosterForMatchupPeriod.entries[].status` | str |
| `$.schedule[].home.teamId` | int |
| `$.schedule[].home.tiebreak` | float |
| `$.schedule[].home.totalPoints` | float |
| `$.schedule[].home.totalProjectedPoints` | float |
| `$.schedule[].id` | int |
| `$.schedule[].matchupPeriodId` | int |
| `$.schedule[].playoffTierType` | str |
| `$.schedule[].winner` | str |
| `$.scoringPeriodId` | int |
| `$.seasonId` | int |
| `$.segmentId` | int |
| `$.settings` | dict |
| `$.settings.isCustomizable` | bool |
| `$.settings.isPublic` | bool |
| `$.settings.scheduleSettings` | dict |
| `$.settings.scheduleSettings.divisions` | list |
| `$.settings.scheduleSettings.divisions[]` | dict |
| `$.settings.scheduleSettings.divisions[].id` | int |
| `$.settings.scheduleSettings.divisions[].name` | str |
| `$.settings.scheduleSettings.matchupPeriods` | dict |
| `$.settings.scheduleSettings.matchupPeriods.{id}` | list |
| `$.settings.scheduleSettings.matchupPeriods.{id}[]` | int |
| `$.settings.scheduleSettings.periodTypeId` | int |
| `$.settings.scoringSettings` | dict |
| `$.settings.scoringSettings.scoringItems` | list |
| `$.settings.scoringSettings.scoringItems[]` | dict |
| `$.settings.scoringSettings.scoringItems[].isReverseItem` | bool |
| `$.settings.scoringSettings.scoringItems[].points` | float |
| `$.settings.scoringSettings.scoringItems[].statId` | int |
| `$.status` | dict |
| `$.status.activatedDate` | int |
| `$.status.createdAsLeagueType` | int |
| `$.status.currentLeagueType` | int |
| `$.status.currentMatchupPeriod` | int |
| `$.status.finalScoringPeriod` | int |
| `$.status.firstScoringPeriod` | int |
| `$.status.isActive` | bool |
| `$.status.isExpired` | bool |
| `$.status.isFull` | bool |
| `$.status.isPlayoffMatchupEdited` | bool |
| `$.status.isToBeDeleted` | bool |
| `$.status.isViewable` | bool |
| `$.status.isWaiverOrderEdited` | bool |
| `$.status.latestScoringPeriod` | int |
| `$.status.previousSeasons` | list |
| `$.status.previousSeasons[]` | int |
| `$.status.standingsUpdateDate` | int |
| `$.status.teamsJoined` | int |
| `$.status.transactionScoringPeriod` | int |
| `$.status.waiverLastExecutionDate` | int |
| `$.status.waiverProcessStatus` | dict |
| `$.status.waiverProcessStatus.{timestamp}` | int |
| `$.teams` | list |
| `$.teams[]` | dict |
| `$.teams[].abbrev` | str |
| `$.teams[].divisionId` | int |
| `$.teams[].id` | int |
| `$.teams[].logo` | str |
| `$.teams[].name` | str |
| `$.teams[].rankCalculatedFinal` | int |
| `$.teams[].record` | dict |
| `$.teams[].record.overall` | dict |
| `$.teams[].record.overall.losses` | int |
| `$.teams[].record.overall.ties` | int |
| `$.teams[].record.overall.wins` | int |
| `$.teams[].roster` | dict |
| `$.teams[].roster.appliedStatTotal` | float |
| `$.teams[].roster.entries` | list |
| `$.teams[].roster.entries[]` | dict |
| `$.teams[].roster.entries[].acquisitionDate` | null |
| `$.teams[].roster.entries[].acquisitionType` | null |
| `$.teams[].roster.entries[].injuryStatus` | str |
| `$.teams[].roster.entries[].lineupSlotId` | int |
| `$.teams[].roster.entries[].pendingTransactionIds` | null |
| `$.teams[].roster.entries[].playerId` | int |
| `$.teams[].roster.entries[].playerPoolEntry` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.appliedStatTotal` | float |
| `$.teams[].roster.entries[].playerPoolEntry.id` | int |
| `$.teams[].roster.entries[].playerPoolEntry.keeperValue` | int |
| `$.teams[].roster.entries[].playerPoolEntry.keeperValueFuture` | int |
| `$.teams[].roster.entries[].playerPoolEntry.lineupLocked` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.onTeamId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.active` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.player.defaultPositionId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.ELIMINATION` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.ELIMINATION.auctionValue` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.ELIMINATION.published` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.ELIMINATION.rank` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.ELIMINATION.rankSourceId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.ELIMINATION.rankType` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.ELIMINATION.slotId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.PPR` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.PPR.auctionValue` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.PPR.published` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.PPR.rank` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.PPR.rankSourceId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.PPR.rankType` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.PPR.slotId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.STANDARD` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.STANDARD.auctionValue` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.STANDARD.published` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.STANDARD.rank` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.STANDARD.rankSourceId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.STANDARD.rankType` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.STANDARD.slotId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.SUPERFLEX` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.SUPERFLEX.auctionValue` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.SUPERFLEX.published` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.SUPERFLEX.rank` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.SUPERFLEX.rankSourceId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.SUPERFLEX.rankType` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.draftRanksByRankType.SUPERFLEX.slotId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.droppable` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.player.eligibleSlots` | list |
| `$.teams[].roster.entries[].playerPoolEntry.player.eligibleSlots[]` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.firstName` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.fullName` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.id` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.injured` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.player.injuryStatus` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.jersey` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.lastName` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.lastNewsDate` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.lastVideoDate` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.outlooks` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.outlooks.outlooksByWeek` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.outlooks.outlooksByWeek.{id}` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.ownership` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.ownership.auctionValueAverage` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.ownership.averageDraftPosition` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.ownership.percentChange` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.ownership.percentOwned` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.ownership.percentStarted` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.proTeamId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings.{id}` | list |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings.{id}[]` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings.{id}[].auctionValue` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings.{id}[].averageRank` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings.{id}[].published` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings.{id}[].rank` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings.{id}[].rankSourceId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings.{id}[].rankType` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.rankings.{id}[].slotId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.seasonOutlook` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats` | list |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[]` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].appliedAverage` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].appliedStats` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].appliedStats.{id}` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].appliedTotal` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].appliedTotalCeiling` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].externalId` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].id` | str |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].lastUpdateInfo` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].proTeamId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].scoringPeriodId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].seasonId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].statSourceId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].statSplitTypeId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].stats` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].stats.{id}` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].variance` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.player.stats[].variance.{id}` | float |
| `$.teams[].roster.entries[].playerPoolEntry.player.universeId` | int |
| `$.teams[].roster.entries[].playerPoolEntry.ratings` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.ratings.{id}` | dict |
| `$.teams[].roster.entries[].playerPoolEntry.ratings.{id}.positionalRanking` | int |
| `$.teams[].roster.entries[].playerPoolEntry.ratings.{id}.totalRanking` | int |
| `$.teams[].roster.entries[].playerPoolEntry.ratings.{id}.totalRating` | float |
| `$.teams[].roster.entries[].playerPoolEntry.rosterLocked` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.status` | str |
| `$.teams[].roster.entries[].playerPoolEntry.tradeLocked` | bool |
| `$.teams[].roster.entries[].playerPoolEntry.waiverProcessDate` | int |
| `$.teams[].roster.entries[].status` | str |
| `$.teams[].roster.tradeReservedEntries` | int |

</details>

<details><summary><b>Transactions</b> (63 paths)</summary>

| Path | Type |
|---|---|
| `$` | dict |
| `$.draftDetail` | dict |
| `$.draftDetail.drafted` | bool |
| `$.draftDetail.inProgress` | bool |
| `$.gameId` | int |
| `$.id` | int |
| `$.scoringPeriodId` | int |
| `$.seasonId` | int |
| `$.segmentId` | int |
| `$.status` | dict |
| `$.status.activatedDate` | int |
| `$.status.createdAsLeagueType` | int |
| `$.status.currentLeagueType` | int |
| `$.status.currentMatchupPeriod` | int |
| `$.status.finalScoringPeriod` | int |
| `$.status.firstScoringPeriod` | int |
| `$.status.isActive` | bool |
| `$.status.isExpired` | bool |
| `$.status.isFull` | bool |
| `$.status.isPlayoffMatchupEdited` | bool |
| `$.status.isToBeDeleted` | bool |
| `$.status.isViewable` | bool |
| `$.status.isWaiverOrderEdited` | bool |
| `$.status.lastUpdateInfo` | dict |
| `$.status.lastUpdateInfo.clientAddress` | null |
| `$.status.lastUpdateInfo.platform` | str |
| `$.status.lastUpdateInfo.source` | str |
| `$.status.latestScoringPeriod` | int |
| `$.status.previousSeasons` | list |
| `$.status.previousSeasons[]` | int |
| `$.status.standingsUpdateDate` | int |
| `$.status.teamsJoined` | int |
| `$.status.transactionScoringPeriod` | int |
| `$.status.waiverLastExecutionDate` | int |
| `$.status.waiverProcessStatus` | dict |
| `$.status.waiverProcessStatus.{timestamp}` | int |
| `$.transactions` | list |
| `$.transactions[]` | dict |
| `$.transactions[].bidAmount` | int |
| `$.transactions[].executionType` | str |
| `$.transactions[].id` | str |
| `$.transactions[].isActingAsTeamOwner` | bool |
| `$.transactions[].isLeagueManager` | bool |
| `$.transactions[].isPending` | bool |
| `$.transactions[].items` | list |
| `$.transactions[].items[]` | dict |
| `$.transactions[].items[].fromLineupSlotId` | int |
| `$.transactions[].items[].fromTeamId` | int |
| `$.transactions[].items[].isKeeper` | bool |
| `$.transactions[].items[].overallPickNumber` | int |
| `$.transactions[].items[].playerId` | int |
| `$.transactions[].items[].toLineupSlotId` | int |
| `$.transactions[].items[].toTeamId` | int |
| `$.transactions[].items[].type` | str |
| `$.transactions[].memberId` | str |
| `$.transactions[].processDate` | int |
| `$.transactions[].proposedDate` | int |
| `$.transactions[].rating` | int |
| `$.transactions[].relatedTransactionId` | str |
| `$.transactions[].scoringPeriodId` | int |
| `$.transactions[].status` | str |
| `$.transactions[].teamId` | int |
| `$.transactions[].type` | str |

</details>

<details><summary><b>Player info</b> (109 paths)</summary>

| Path | Type |
|---|---|
| `$` | dict |
| `$.players` | list |
| `$.players[]` | dict |
| `$.players[].draftAuctionValue` | int |
| `$.players[].droppedByEliminatedTeam` | bool |
| `$.players[].id` | int |
| `$.players[].keeperValue` | int |
| `$.players[].keeperValueFuture` | int |
| `$.players[].lineupLocked` | bool |
| `$.players[].onTeamId` | int |
| `$.players[].player` | dict |
| `$.players[].player.active` | bool |
| `$.players[].player.defaultPositionId` | int |
| `$.players[].player.draftRanksByRankType` | dict |
| `$.players[].player.draftRanksByRankType.ELIMINATION` | dict |
| `$.players[].player.draftRanksByRankType.ELIMINATION.auctionValue` | int |
| `$.players[].player.draftRanksByRankType.ELIMINATION.published` | bool |
| `$.players[].player.draftRanksByRankType.ELIMINATION.rank` | int |
| `$.players[].player.draftRanksByRankType.ELIMINATION.rankSourceId` | int |
| `$.players[].player.draftRanksByRankType.ELIMINATION.rankType` | str |
| `$.players[].player.draftRanksByRankType.ELIMINATION.slotId` | int |
| `$.players[].player.draftRanksByRankType.PPR` | dict |
| `$.players[].player.draftRanksByRankType.PPR.auctionValue` | int |
| `$.players[].player.draftRanksByRankType.PPR.published` | bool |
| `$.players[].player.draftRanksByRankType.PPR.rank` | int |
| `$.players[].player.draftRanksByRankType.PPR.rankSourceId` | int |
| `$.players[].player.draftRanksByRankType.PPR.rankType` | str |
| `$.players[].player.draftRanksByRankType.PPR.slotId` | int |
| `$.players[].player.draftRanksByRankType.STANDARD` | dict |
| `$.players[].player.draftRanksByRankType.STANDARD.auctionValue` | int |
| `$.players[].player.draftRanksByRankType.STANDARD.published` | bool |
| `$.players[].player.draftRanksByRankType.STANDARD.rank` | int |
| `$.players[].player.draftRanksByRankType.STANDARD.rankSourceId` | int |
| `$.players[].player.draftRanksByRankType.STANDARD.rankType` | str |
| `$.players[].player.draftRanksByRankType.STANDARD.slotId` | int |
| `$.players[].player.draftRanksByRankType.SUPERFLEX` | dict |
| `$.players[].player.draftRanksByRankType.SUPERFLEX.auctionValue` | int |
| `$.players[].player.draftRanksByRankType.SUPERFLEX.published` | bool |
| `$.players[].player.draftRanksByRankType.SUPERFLEX.rank` | int |
| `$.players[].player.draftRanksByRankType.SUPERFLEX.rankSourceId` | int |
| `$.players[].player.draftRanksByRankType.SUPERFLEX.rankType` | str |
| `$.players[].player.draftRanksByRankType.SUPERFLEX.slotId` | int |
| `$.players[].player.droppable` | bool |
| `$.players[].player.eligibleSlots` | list |
| `$.players[].player.eligibleSlots[]` | int |
| `$.players[].player.firstName` | str |
| `$.players[].player.fullName` | str |
| `$.players[].player.id` | int |
| `$.players[].player.injured` | bool |
| `$.players[].player.injuryStatus` | str |
| `$.players[].player.jersey` | str |
| `$.players[].player.lastName` | str |
| `$.players[].player.lastNewsDate` | int |
| `$.players[].player.lastVideoDate` | int |
| `$.players[].player.outlooks` | dict |
| `$.players[].player.outlooks.outlooksByWeek` | dict |
| `$.players[].player.outlooks.outlooksByWeek.{id}` | str |
| `$.players[].player.ownership` | dict |
| `$.players[].player.ownership.activityLevel` | null |
| `$.players[].player.ownership.auctionValueAverage` | float |
| `$.players[].player.ownership.auctionValueAverageChange` | float |
| `$.players[].player.ownership.averageDraftPosition` | float |
| `$.players[].player.ownership.averageDraftPositionPercentChange` | float |
| `$.players[].player.ownership.date` | int |
| `$.players[].player.ownership.leagueType` | int |
| `$.players[].player.ownership.percentChange` | float |
| `$.players[].player.ownership.percentOwned` | float |
| `$.players[].player.ownership.percentStarted` | float |
| `$.players[].player.proTeamId` | int |
| `$.players[].player.rankings` | dict |
| `$.players[].player.rankings.{id}` | list |
| `$.players[].player.rankings.{id}[]` | dict |
| `$.players[].player.rankings.{id}[].auctionValue` | int |
| `$.players[].player.rankings.{id}[].averageRank` | float |
| `$.players[].player.rankings.{id}[].published` | bool |
| `$.players[].player.rankings.{id}[].rank` | int |
| `$.players[].player.rankings.{id}[].rankSourceId` | int |
| `$.players[].player.rankings.{id}[].rankType` | str |
| `$.players[].player.rankings.{id}[].slotId` | int |
| `$.players[].player.seasonOutlook` | str |
| `$.players[].player.stats` | list |
| `$.players[].player.stats[]` | dict |
| `$.players[].player.stats[].appliedAverage` | float |
| `$.players[].player.stats[].appliedTotal` | float |
| `$.players[].player.stats[].externalId` | str |
| `$.players[].player.stats[].id` | str |
| `$.players[].player.stats[].proTeamId` | int |
| `$.players[].player.stats[].scoringPeriodId` | int |
| `$.players[].player.stats[].seasonId` | int |
| `$.players[].player.stats[].statSourceId` | int |
| `$.players[].player.stats[].statSplitTypeId` | int |
| `$.players[].player.stats[].stats` | dict |
| `$.players[].player.stats[].stats.{id}` | float |
| `$.players[].ratings` | dict |
| `$.players[].ratings.{id}` | dict |
| `$.players[].ratings.{id}.positionalRanking` | int |
| `$.players[].ratings.{id}.totalRanking` | int |
| `$.players[].ratings.{id}.totalRating` | float |
| `$.players[].rosterLocked` | bool |
| `$.players[].status` | str |
| `$.players[].tradeLocked` | bool |
| `$.positionAgainstOpponent` | dict |
| `$.positionAgainstOpponent.positionalRatings` | dict |
| `$.positionAgainstOpponent.positionalRatings.{id}` | dict |
| `$.positionAgainstOpponent.positionalRatings.{id}.average` | float |
| `$.positionAgainstOpponent.positionalRatings.{id}.ratingsByOpponent` | dict |
| `$.positionAgainstOpponent.positionalRatings.{id}.ratingsByOpponent.{id}` | dict |
| `$.positionAgainstOpponent.positionalRatings.{id}.ratingsByOpponent.{id}.average` | float |
| `$.positionAgainstOpponent.positionalRatings.{id}.ratingsByOpponent.{id}.rank` | int |

</details>

<details><summary><b>NFL teams & schedule</b> (109 paths)</summary>

| Path | Type |
|---|---|
| `$` | dict |
| `$.display` | bool |
| `$.settings` | dict |
| `$.settings.defaultDraftPosition` | int |
| `$.settings.draftLobbyMinimumLeagueCount` | int |
| `$.settings.gameNotificationSettings` | dict |
| `$.settings.gameNotificationSettings.availabilityNotificationsEnabled` | bool |
| `$.settings.gameNotificationSettings.draftNotificationsEnabled` | bool |
| `$.settings.gameNotificationSettings.injuryNotificationsEnabled` | bool |
| `$.settings.gameNotificationSettings.lineupNotificationsEnabled` | bool |
| `$.settings.gameNotificationSettings.positionEligibilityNotificationsEnabled` | bool |
| `$.settings.gameNotificationSettings.rosterNewsNotificationsEnabled` | bool |
| `$.settings.gameNotificationSettings.startBenchNotificationsEnabled` | bool |
| `$.settings.gameNotificationSettings.tradeNotificationsEnabled` | bool |
| `$.settings.gated` | bool |
| `$.settings.playerOwnershipSettings` | dict |
| `$.settings.playerOwnershipSettings.firstGameDate` | int |
| `$.settings.playerOwnershipSettings.lastGameDate` | int |
| `$.settings.playerOwnershipSettings.startDate` | int |
| `$.settings.proTeams` | list |
| `$.settings.proTeams[]` | dict |
| `$.settings.proTeams[].abbrev` | str |
| `$.settings.proTeams[].byeWeek` | int |
| `$.settings.proTeams[].id` | int |
| `$.settings.proTeams[].location` | str |
| `$.settings.proTeams[].name` | str |
| `$.settings.proTeams[].proGamesByScoringPeriod` | dict |
| `$.settings.proTeams[].proGamesByScoringPeriod.{id}` | list |
| `$.settings.proTeams[].proGamesByScoringPeriod.{id}[]` | dict |
| `$.settings.proTeams[].proGamesByScoringPeriod.{id}[].awayProTeamId` | int |
| `$.settings.proTeams[].proGamesByScoringPeriod.{id}[].date` | int |
| `$.settings.proTeams[].proGamesByScoringPeriod.{id}[].homeProTeamId` | int |
| `$.settings.proTeams[].proGamesByScoringPeriod.{id}[].id` | int |
| `$.settings.proTeams[].proGamesByScoringPeriod.{id}[].scoringPeriodId` | int |
| `$.settings.proTeams[].proGamesByScoringPeriod.{id}[].startTimeTBD` | bool |
| `$.settings.proTeams[].proGamesByScoringPeriod.{id}[].statsOfficial` | bool |
| `$.settings.proTeams[].proGamesByScoringPeriod.{id}[].validForLocking` | bool |
| `$.settings.proTeams[].teamPlayersByPosition` | dict |
| `$.settings.proTeams[].teamPlayersByPosition.{id}` | int |
| `$.settings.proTeams[].universeId` | int |
| `$.settings.readOnly` | bool |
| `$.settings.statIdToOverridePosition` | dict |
| `$.settings.statIdToOverridePosition.{id}` | int |
| `$.settings.teamActivityEnabled` | bool |
| `$.settings.typeNames` | dict |
| `$.settings.typeNames.acquisitionTypes` | list |
| `$.settings.typeNames.acquisitionTypes[]` | str |
| `$.settings.typeNames.draftOrderTypes` | list |
| `$.settings.typeNames.draftOrderTypes[]` | str |
| `$.settings.typeNames.draftTypes` | list |
| `$.settings.typeNames.draftTypes[]` | str |
| `$.settings.typeNames.executionTypes` | list |
| `$.settings.typeNames.executionTypes[]` | str |
| `$.settings.typeNames.injuryStatusTypes` | list |
| `$.settings.typeNames.injuryStatusTypes[]` | str |
| `$.settings.typeNames.inviteTypes` | list |
| `$.settings.typeNames.inviteTypes[]` | str |
| `$.settings.typeNames.keeperOrderTypes` | list |
| `$.settings.typeNames.keeperOrderTypes[]` | str |
| `$.settings.typeNames.leagueSubTypes` | list |
| `$.settings.typeNames.leagueSubTypes[]` | str |
| `$.settings.typeNames.locktimeTypes` | list |
| `$.settings.typeNames.locktimeTypes[]` | str |
| `$.settings.typeNames.logoTypes` | list |
| `$.settings.typeNames.logoTypes[]` | str |
| `$.settings.typeNames.matchupTieRuleTypes` | list |
| `$.settings.typeNames.matchupTieRuleTypes[]` | str |
| `$.settings.typeNames.messageTypes` | list |
| `$.settings.typeNames.messageTypes[]` | str |
| `$.settings.typeNames.moveTypes` | list |
| `$.settings.typeNames.moveTypes[]` | str |
| `$.settings.typeNames.notificationTypes` | list |
| `$.settings.typeNames.notificationTypes[]` | str |
| `$.settings.typeNames.periodTypes` | list |
| `$.settings.typeNames.periodTypes[]` | str |
| `$.settings.typeNames.playerOwnershipActivityLevels` | list |
| `$.settings.typeNames.playerOwnershipActivityLevels[]` | str |
| `$.settings.typeNames.playerStatusTypes` | list |
| `$.settings.typeNames.playerStatusTypes[]` | str |
| `$.settings.typeNames.playoffTierTypes` | list |
| `$.settings.typeNames.playoffTierTypes[]` | str |
| `$.settings.typeNames.pollTypes` | list |
| `$.settings.typeNames.pollTypes[]` | str |
| `$.settings.typeNames.rankTypes` | list |
| `$.settings.typeNames.rankTypes[]` | str |
| `$.settings.typeNames.recordSeedingRuleTypes` | list |
| `$.settings.typeNames.recordSeedingRuleTypes[]` | str |
| `$.settings.typeNames.restrictionTypes` | list |
| `$.settings.typeNames.restrictionTypes[]` | str |
| `$.settings.typeNames.resultTypes` | list |
| `$.settings.typeNames.resultTypes[]` | str |
| `$.settings.typeNames.rosterInjuryStatusTypes` | list |
| `$.settings.typeNames.rosterInjuryStatusTypes[]` | str |
| `$.settings.typeNames.rosterStatusTypes` | list |
| `$.settings.typeNames.rosterStatusTypes[]` | str |
| `$.settings.typeNames.scoringTypes` | list |
| `$.settings.typeNames.scoringTypes[]` | str |
| `$.settings.typeNames.topicTypes` | list |
| `$.settings.typeNames.topicTypes[]` | str |
| `$.settings.typeNames.tradeBlockStatusTypes` | list |
| `$.settings.typeNames.tradeBlockStatusTypes[]` | str |
| `$.settings.typeNames.transactionStatusTypes` | list |
| `$.settings.typeNames.transactionStatusTypes[]` | str |
| `$.settings.typeNames.transactionTeamActionTypes` | list |
| `$.settings.typeNames.transactionTeamActionTypes[]` | str |
| `$.settings.typeNames.transactionTypes` | list |
| `$.settings.typeNames.transactionTypes[]` | str |
| `$.settings.typeNames.winnerTypes` | list |
| `$.settings.typeNames.winnerTypes[]` | str |

</details>
