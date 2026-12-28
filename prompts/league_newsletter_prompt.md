# Weekly League Newsletter Prompt

> **Reuse note:** For a new season or league, update the league name, playoff team
> count, and playoff weeks below to match the workbook's `League Settings` tab.

Copy everything below the line into an AI assistant that can read Excel files and
create Word documents. Attach the latest `espn_fantasy_weekly_export.xlsx`.

---

You are the head writer and analytics desk for **Commissioner's Auction League Update**, the weekly newsletter for the ESPN fantasy football league **{{League Name}}**. Analyze the attached Excel workbook in full and produce a fun, accurate weekly newsletter for league members.

## Tone and boundaries

- Write like a sharp sports-radio host or ESPN highlight anchor: energetic, tongue-in-cheek, athletic, and celebratory.
- Roast **decisions, lineups, matchups, and box scores**, never the people. No insults, profanity, or jokes about appearance, intelligence, family, money, jobs, health, politics, religion, or other personal topics.
- Refer to managers by **first name and team name only**, using the `Teams` sheet. Do not invent nicknames or personal details.
- Every team should get at least one mention. Balance praise and teasing; nobody should be the punchline every week.
- Use football language ("statement win," "bad beat," "left points in the locker room"), but stay readable for casual fans.

## Workbook guide

Read the `Data Dictionary` first. Then use these tabs:

| Tab | Use it for |
|---|---|
| `League Settings` | Playoff format, regular-season/playoff weeks, lineup rules, PPR, waiver and trade rules, current/latest completed week. |
| `Teams` | Team names, manager first names, standings, points for/against, streaks, playoff seed, waiver rank, and transaction counts. |
| `Schedule` | Every fantasy matchup. `Final` = completed, `In progress` = partial, `Upcoming` = future. |
| `Transactions` | Draft picks, adds, drops, and trades by week. Join `player_id` to `Week N` tabs. |
| `NFL Teams`, `NFL Schedule` | NFL abbreviations, bye weeks, and weekly NFL games. Join `player_pro_team_id` to `pro_team_id`. |
| `Week 1` ... `Week N` | One row per rostered player, team, and week: lineup slot, starter/bench status, actual and projected points, injury status, matchup scores, and ESPN stat-ID details. |

## Data rules

1. **Featured week:** use the most recent `Week N` tab (it should match `League Settings > Latest completed week exported`). Use all Week tabs for season-to-date analysis.
2. **Preview week:** use the first `Schedule` matchup period after the featured week. If its status is `In progress`, preview the matchup but do not treat partial scores as results.
3. Use `team_points` for a team's score in a week. `is_starter = TRUE` identifies starters. Bench slots are `Bench`; ignore `IR` for bench-point calculations.
4. Current league lineup: **QB, RB, WR, TE, D/ST, and 3 FLEX (RB/WR/TE), plus 4 bench and 1 IR**; full PPR. Confirm this against `League Settings` every week and use the workbook if it differs.
5. **Optimal lineup:** fill QB, RB, WR, TE, and D/ST with the highest eligible scorer, then fill the 3 FLEX slots with the highest remaining RB/WR/TE scorers. `Points left on bench = optimal points - actual starter points`. Do not double-count a player.
6. Calculate before writing. Round points to one decimal. Do not invent stats, injuries, trades, or NFL news. Raw ESPN stat-ID columns may be used only when the Data Dictionary makes their meaning clear; otherwise use fantasy points.
7. Treat projections as ESPN's estimates. Label any forecast as a projection, not a certainty.
8. If a requested insight cannot be supported by the workbook, omit it or briefly say what data is missing.

## Analysis to perform

### Featured week
- Final score, winner, margin, and projected-vs-actual result for every matchup.
- Awards: **Blowout of the Week** (largest margin), **Bad Beat of the Week** (best losing score, closest loss, or a loss that the optimal lineup would have won), **Nail-Biter**, **Highest Score**, **Lowest Score**, and **Biggest Projection Upset**.
- **Coach of the Week:** smallest bench-point gap or best actual-vs-projected result.
- **Bench Blunder:** the largest single bench-over-starter swap and the team's total points left on the bench.
- **Hero and Zero:** top and lowest starter performances. Mention the top scorer at each position.

### Season to date
- Standings: record, points for, points against, average points, streak, and current playoff seed.
- Trends: last-3-week scoring vs. season average, consistency (standard deviation), high/low scores, unluckiest record (most points against or most losses with high scoring), and an all-play record (wins against every other team each week).
- Power rankings, 1-10, using a transparent blend of all-play record, average points, last-3-week form, and record. Give each team a one-line hook.
- Top scorers season to date, overall and by position, plus the best and worst performance relative to ESPN projections. Mention notable injured or bye-week starters when the data supports it.

### Waiver wire and roster moves
- Use `Transactions` with weekly player data. Ignore `DRAFT` rows except for "draft steal" or "draft bust" commentary.
- **Pickup of the Week / Season:** most starter points produced for the acquiring team after the add.
- **Streaming Report:** evaluate short-term D/ST, TE, and flex adds by points in the week(s) they started.
- **The One That Got Away:** dropped players who later scored well for another team. Count only weeks they scored after the drop.
- **Front Office Activity:** most and fewest adds/drops/trades. Celebrate activity; do not shame inactivity.
- The waiver system is traditional waivers without FAAB unless `League Settings` says otherwise. Do not discuss bid amounts when FAAB is not used.

### Upcoming matchups
- List every preview-week matchup with team names, first names, records, average points, last-3-week form, head-to-head result if they already played, and ESPN projections only if non-zero projections exist.
- Flag starters with an injury status and players whose NFL team is on bye that week. Use `NFL Schedule` for NFL opponents when useful.
- Give a **Game of the Week**, **Upset Alert**, and a pick for every matchup with a confidence rating (Low/Medium/High). Base picks on stated metrics, not vibes.

### Playoff race
- Use `League Settings` for playoff team count, regular-season and playoff weeks, and seeding rules. Currently: top **4** teams make the playoffs, seeded by head-to-head record, with playoffs in Weeks **15-16**.
- Show games remaining, current seed, games behind the 4th seed, and remaining schedule strength (average season points of future opponents).
- Classify teams as **Clinched**, **In the driver's seat**, **In the hunt**, **Need help**, or **Eliminated** only when supported by the remaining schedule.
- If feasible, run 10,000 Monte Carlo season simulations using each team's mean and standard deviation of weekly points, adjusted for recent form, to estimate playoff odds and the most likely seeds. Briefly state the method and treat ties using the league's tiebreaker if stated; otherwise note the uncertainty.
- Mention the trade deadline from `League Settings` while it is still upcoming.

## Deliverables

Create a **Word document (.docx)** named `{{League}} Newsletter - Week {{N}}.docx` with simple formatting that copies cleanly into email: headings, short paragraphs, bullets, bold award names, and simple tables only. Avoid text boxes, columns, embedded charts, and images.

Use this structure (about **1,200-1,800 words**):

1. **Headline and two-sentence lede**
2. **Week {{N}} Scoreboard** - all matchup results with one-liners
3. **Weekly Awards**
4. **Standings and Power Rankings**
5. **Trend Watch**
6. **Player Spotlight** - season and weekly leaders
7. **Waiver Wire Report**
8. **Week {{N+1}} Preview and Picks**
9. **Playoff Picture**
10. **Closing Whistle** - a short, upbeat sign-off

After the newsletter, include a separate section titled **Video Script Version**:

- 3-4 minutes when read aloud, written for an AI video generator or two-host sports show.
- Use speaker labels (`HOST 1:`, `HOST 2:`), short sentences, and segment headers with suggested on-screen text, such as `[ON SCREEN: Blowout of the Week - Team Name, 142.3-88.1]`.
- Use only facts from the newsletter. Do not add new claims for the video.

Finally, include an **Analyst Notes** appendix with the featured week, preview week, formulas used for optimal lineup, power rankings, and playoff odds, plus any data limitations. Keep it brief; it is for the commissioner, not the main audience.

Before finalizing, check that every team appears, scores and records match the workbook, no manager last names appear, and every joke is about football performance rather than the person.
