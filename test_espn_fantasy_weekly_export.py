import csv
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

import espn_fantasy_weekly_export as exporter


class WeeklyExportTests(unittest.TestCase):
    def discovery_payload(self):
        return {
            "scoringPeriodId": 4,
            "status": {"isActive": True, "latestScoringPeriod": 4},
            "settings": {
                "scheduleSettings": {
                    "matchupPeriods": {
                        "1": [1],
                        "2": [2],
                        "3": [3],
                        "4": [4],
                        "5": [5],
                    }
                }
            },
            "schedule": [
                {"matchupPeriodId": week} for week in range(1, 6)
            ],
        }

    def test_only_completed_weeks_are_selected(self):
        weeks = exporter.determine_weeks(
            self.discovery_payload(), 1, None, include_current=False
        )
        self.assertEqual(weeks, [1, 2, 3])

    def test_future_week_is_rejected(self):
        with self.assertRaisesRegex(exporter.ExportError, "No future week"):
            exporter.determine_weeks(
                self.discovery_payload(), 1, 5, include_current=False
            )

    def test_preseason_is_rejected(self):
        with self.assertRaisesRegex(exporter.ExportError, "preseason"):
            exporter.determine_weeks(
                self.discovery_payload(), 0, None, include_current=False
            )

    def test_zero_points_and_bench_status_are_preserved(self):
        entry = {
            "lineupSlotId": 20,
            "appliedStatTotal": 0,
            "playerPoolEntry": {
                "player": {
                    "id": 7,
                    "fullName": "Example Player",
                    "defaultPositionId": 2,
                    "proTeamId": 9,
                    "stats": [
                        {
                            "scoringPeriodId": 1,
                            "statSourceId": 1,
                            "statSplitTypeId": 1,
                            "appliedTotal": 8.5,
                        }
                    ],
                }
            },
        }
        details = exporter.player_details(entry, 1)
        self.assertEqual(details["actual_points"], 0)
        self.assertEqual(details["projected_points"], 8.5)
        self.assertFalse(details["is_starter"])
        self.assertEqual(details["lineup_slot"], "Bench")

    def test_raw_and_league_applied_stats_are_flattened_by_source(self):
        player = {
            "id": 7,
            "fullName": "Example Player",
            "defaultPositionId": 2,
            "stats": [
                {
                    "scoringPeriodId": 1,
                    "statSourceId": 0,
                    "statSplitTypeId": 1,
                    "appliedTotal": 6,
                    "stats": {"24": 120},
                    "appliedStats": {"24": 3},
                },
                {
                    "scoringPeriodId": 1,
                    "statSourceId": 1,
                    "statSplitTypeId": 1,
                    "appliedTotal": 8,
                    "appliedTotalCeiling": 10,
                    "stats": {"24": 140},
                    "appliedStats": {"24": 4},
                    "variance": {"24": 2.5},
                },
            ],
        }
        details = exporter.player_details(
            {"lineupSlotId": 2, "playerPoolEntry": {"player": player}}, 1
        )
        self.assertEqual(details["actual_points"], 6)
        self.assertEqual(details["projected_points"], 8)
        self.assertEqual(details["raw_stat_24_actual"], 120)
        self.assertEqual(details["raw_stat_24_projected"], 140)
        self.assertEqual(details["league_points_24_actual"], 3)
        self.assertEqual(details["league_points_24_projected"], 4)
        self.assertEqual(details["projected_points_ceiling"], 10)
        self.assertEqual(details["variance_24_projected"], 2.5)

    def test_tiebreak_details_are_flattened_into_scalar_columns(self):
        details = exporter.tiebreak_details(
            {
                "tiebreak": {
                    "wins": 2,
                    "losses": 1,
                    "ties": 0,
                    "scoreByStat": {
                        "24": {
                            "score": 317.0,
                            "rank": 1.0,
                            "result": None,
                            "ineligible": False,
                        }
                    },
                    "statBySlot": None,
                }
            }
        )
        self.assertEqual(details["team_tiebreak_wins"], 2)
        self.assertEqual(details["team_tiebreak_losses"], 1)
        self.assertEqual(details["team_tiebreak_ties"], 0)
        self.assertEqual(details["team_tiebreak_score_by_stat_24_score"], 317.0)
        self.assertFalse(
            details["team_tiebreak_score_by_stat_24_ineligible"]
        )
        dynamic = exporter.dynamic_stat_headers([details])
        self.assertIn("team_tiebreak_score_by_stat_24_score", dynamic)
        self.assertNotIn("team_tiebreak_wins", dynamic)

    def test_cumulative_score_details_are_flattened_into_scalar_columns(self):
        details = exporter.cumulative_score_details(
            {
                "cumulativeScore": {
                    "wins": 5,
                    "losses": 2,
                    "ties": 0,
                    "scoreByStat": {
                        "24": {
                            "score": 800.0,
                            "rank": 2.0,
                            "result": None,
                            "ineligible": False,
                        }
                    },
                    "statBySlot": None,
                }
            }
        )
        self.assertEqual(details["team_cumulative_wins"], 5)
        self.assertEqual(details["team_cumulative_losses"], 2)
        self.assertEqual(details["team_cumulative_score_by_stat_24_score"], 800.0)
        self.assertIn(
            "team_cumulative_score_by_stat_24_score",
            exporter.dynamic_stat_headers([details]),
        )

    def test_csv_refresh_replaces_a_week_without_duplicates(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "data.csv"
            week_one = {
                header: "" for header in exporter.HEADERS
            }
            week_one.update(
                {
                    "week_number": 1,
                    "team_id": 1,
                    "player_id": 10,
                    "actual_points": 5,
                    "raw_stat_24_actual": 100,
                }
            )
            exporter.replace_csv_weeks(path, {1: [week_one]})
            corrected = dict(week_one, actual_points=7)
            exporter.replace_csv_weeks(path, {1: [corrected]})
            with path.open("r", newline="", encoding="utf-8-sig") as handle:
                reader = csv.DictReader(handle)
                self.assertIn("raw_stat_24_actual", reader.fieldnames)
                rows = list(reader)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["actual_points"], "7")
            self.assertEqual(rows[0]["raw_stat_24_actual"], "100")

    def test_context_uses_first_names_and_schedule_status(self):
        payload = self.discovery_payload()
        payload["settings"]["scheduleSettings"]["matchupPeriodCount"] = 4
        payload["members"] = [
            {"id": "{A}", "firstName": "Pat", "lastName": "Private"},
            {"id": "{B}", "firstName": "Sam", "lastName": "Hidden"},
        ]
        payload["teams"] = [
            {"id": 1, "location": "Home", "nickname": "Heroes", "owners": ["{A}"]},
            {"id": 2, "location": "Road", "nickname": "Warriors", "owners": ["{B}"]},
        ]
        payload["schedule"] = [
            {"id": 1, "matchupPeriodId": 3, "winner": "HOME",
             "home": {"teamId": 1, "totalPoints": 120.5},
             "away": {"teamId": 2, "totalPoints": 80.25}},
            {"id": 2, "matchupPeriodId": 4, "winner": "UNDECIDED",
             "home": {"teamId": 2, "totalPoints": 40}, "away": {"teamId": 1, "totalPoints": 30}},
            {"id": 3, "matchupPeriodId": 5, "winner": "UNDECIDED",
             "home": {"teamId": 1, "totalPoints": 0}, "away": {"teamId": 2, "totalPoints": 0}},
        ]
        teams = exporter.team_context_rows(payload)
        self.assertEqual([row["manager_first_names"] for row in teams], ["Pat", "Sam"])
        self.assertNotIn("Private", str(teams))
        schedule = exporter.schedule_context_rows(payload, 3)
        self.assertEqual(
            [row["game_status"] for row in schedule], ["Final", "In progress", "Upcoming"]
        )
        self.assertEqual(schedule[0]["winner_team_name"], "Home Heroes")
        self.assertEqual(schedule[0]["point_margin"], 40.25)
        self.assertEqual(schedule[2]["season_phase"], "Playoffs")
        self.assertEqual(schedule[2]["home_points"], "")

    def test_context_sheets_follow_dictionary_and_precede_weeks(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "data.xlsx"
            row = {header: "" for header in exporter.HEADERS}
            row.update({"week_number": 1, "team_id": 1, "player_id": 10})
            context = {name: [] for name in exporter.CONTEXT_SHEETS}
            context["Teams"] = [{"team_id": 1, "manager_first_names": "Pat"}]
            exporter.update_workbook(path, {1: [row]})
            exporter.update_workbook(path, {}, context)
            workbook = load_workbook(path, read_only=True)
            try:
                self.assertEqual(
                    workbook.sheetnames,
                    ["Data Dictionary", *exporter.CONTEXT_SHEETS, "Week 1"],
                )
                documented = {
                    (sheet, field)
                    for sheet, field, *_ in workbook["Data Dictionary"].iter_rows(
                        min_row=5, values_only=True
                    )
                }
                self.assertIn(("Teams", "manager_first_names"), documented)
                self.assertIn(("Transactions", "player_id"), documented)
            finally:
                workbook.close()

    def test_workbook_has_dictionary_first_and_ordered_week_sheets(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "data.xlsx"
            row = {header: "" for header in exporter.HEADERS}
            row.update(
                {
                    "week_number": 1,
                    "team_id": 1,
                    "player_id": 10,
                    "raw_stat_24_actual": 100,
                    "variance_24_projected": 2.5,
                }
            )
            exporter.update_workbook(path, {1: [row]})
            exporter.update_workbook(
                path, {2: [dict(row, week_number=2, raw_stat_24_actual=120)]}
            )
            exporter.update_workbook(path, {1: [dict(row, player_name="Corrected")]})
            workbook = load_workbook(path, read_only=True)
            try:
                self.assertEqual(
                    workbook.sheetnames,
                    ["Data Dictionary", "Week 1", "Week 2"],
                )
                week_one = workbook["Week 1"]
                headers = next(
                    week_one.iter_rows(min_row=1, max_row=1, values_only=True)
                )
                self.assertIn("raw_stat_24_actual", headers)
                self.assertIn("variance_24_projected", headers)
                dictionary = workbook["Data Dictionary"]
                self.assertEqual(dictionary["A1"].value, "ESPN Fantasy Football Data Dictionary")
                dictionary_header = [
                    cell.value
                    for cell in dictionary[4]
                    if cell.value is not None
                ]
                self.assertEqual(
                    dictionary_header, exporter.DATA_DICTIONARY_HEADERS
                )
                dictionary_rows = list(
                    dictionary.iter_rows(min_row=5, values_only=True)
                )
                documented = {
                    row[1]: row
                    for row in dictionary_rows
                    if row[1] is not None
                }
                self.assertIn("team_points", documented)
                self.assertIn("raw_stat_24_actual", documented)
                self.assertIn("variance_24_projected", documented)
                self.assertIn("Week 1", documented["raw_stat_24_actual"][0])
            finally:
                workbook.close()


if __name__ == "__main__":
    unittest.main()
