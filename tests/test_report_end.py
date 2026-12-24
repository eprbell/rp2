# Copyright 2026 eprbell
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

# R10 of the second review of eprbell/rp2#155: the end of the report and -a. Without -t, a report ends on the date of the last transaction of
# the assets it covers: with -a, of the selected asset only. So rp2_us -a B1 can end in 2024 and use universal application, while a report of
# all the assets applies per-wallet application to B1 from 2025. The review decided to keep this behavior, and asked to log the end of the
# report, to warn when the selected asset still holds units at a report end before the switch, and to test a run without -a.
# The example: 1 B1 bought on Coinbase on June 1st, 2024 and never sold or moved, and 1 B2 bought on February 1st, 2025.

import unittest
from pathlib import Path
from typing import List, Optional, Sequence

from input_file_common import ROOT_PATH, InputRow, RP2Run, run_rp2
from ods_diff import ReportCell, read_sheet_cells, read_sheet_rows

_B1_PURCHASE: InputRow = ["2024-06-01T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 1.0, 100.0, "", "", "", "b1", ""]
_B1_SALE: InputRow = ["2024-07-01T15:00Z", "Coinbase", "Bob", "", "", "Sell", "B1", 1.0, 200.0, 0.0, "", "", "s1", ""]
_B2_PURCHASE: InputRow = ["2025-02-01T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B2", 1.0, 50.0, "", "", "", "b2", ""]
_WARNING: str = (
    "WARNING: B1: the report ends on 2024-06-01, the date of the last transaction of B1 (with -a and without -t), before per-wallet application "
    "starts on 2025-01-01, and 1 B1 are still held then: this report uses universal application only. A report of all the assets, or one with "
    "-t on 2025-01-01 or later, can reach the switch and assign these units to the wallets that hold them"
)


# The assets of the opening allocation report (Summary sheet): none if there is no report.
def _get_allocated_assets(run_result: RP2Run) -> List[str]:
    path: Path = run_result.get_report_path("opening_allocation")
    if not path.exists():
        return []
    rows: List[List[ReportCell]] = read_sheet_cells(path, "Summary") or []
    return [cells[0].text for cells in rows if cells and cells[0].text in ("B1", "B2")]


class TestReportEnd(unittest.TestCase):
    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name

    def _run(self, name: str, arguments: Sequence[str], out_rows: List[InputRow]) -> RP2Run:
        output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path(name)
        command: List[str] = ["rp2_us", "-m", "fifo", *arguments]
        return run_rp2(output_dir, [_B1_PURCHASE], out_rows, [], command=command, other_asset_2_in_rows={"B2": [_B2_PURCHASE]})

    # A report of all the assets (no -a) ends on February 1st, 2025, the last transaction of the input: B1 still holds its coin then, so
    # its unit is assigned to Coinbase at the switch.
    def test_report_of_all_the_assets(self) -> None:
        run_result = self._run("all_assets", [], [])
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        self.assertIn("INFO: Report end: 2025-02-01 (the last transaction of the input)", run_result.output)
        self.assertIn("INFO: B1: universal application before 2025, per-wallet application from 2025", run_result.output)
        self.assertNotIn("WARNING: B1: the report ends", run_result.output)
        want_assets: List[str] = ["B1"]
        self.assertEqual(_get_allocated_assets(run_result), want_assets)

    # With -a B1 the report ends on June 1st, 2024, the last transaction of B1, and uses universal application: B1 still holds its coin, so
    # RP2 warns that a report of all the assets, or one with -t, can reach the switch.
    def test_report_of_the_selected_asset(self) -> None:
        run_result = self._run("selected_asset", ["-a", "B1"], [])
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        self.assertIn("INFO: Report end: 2024-06-01 (the last transaction of B1, the asset selected with -a)", run_result.output)
        self.assertIn(_WARNING, run_result.output)
        self.assertNotIn("per-wallet application from", run_result.output)
        no_assets: List[str] = []
        self.assertEqual(_get_allocated_assets(run_result), no_assets)

    # With -t the report ends on the -t date: with -a B1 -t 2025-03-01 it reaches the switch, so there's no warning.
    def test_selected_asset_with_end_date(self) -> None:
        run_result = self._run("selected_asset_with_end_date", ["-a", "B1", "-t", "2025-03-01"], [])
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        self.assertIn("INFO: Report end: 2025-03-01 (the -t date)", run_result.output)
        self.assertNotIn("WARNING: B1: the report ends", run_result.output)
        want_assets: List[str] = ["B1"]
        self.assertEqual(_get_allocated_assets(run_result), want_assets)

    # If B1 holds nothing at the end of its report (it was sold in July 2024), there's nothing to assign at the switch: no warning.
    def test_no_warning_without_units(self) -> None:
        run_result = self._run("selected_asset_sold", ["-a", "B1"], [_B1_SALE])
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        self.assertIn("INFO: Report end: 2024-07-01 (the last transaction of B1, the asset selected with -a)", run_result.output)
        self.assertNotIn("WARNING: B1: the report ends", run_result.output)


# A holding can be tiny and still have a material cost basis: 0.00000000001 B1 bought for $10 in 2024 (at $1,000,000,000,000 a coin). The
# choice of the application of each year and the -a warning count it as held, like the computation, which allocates it at the switch:
# all of them use RP2's precision (13 decimals). Before the fix the first two used 10 decimals and counted it as nothing: a report that
# ended in 2025 used universal application and allocated nothing, while a report that ended in 2026 (after a sale of the coins in 2026)
# allocated them at the switch of 2025, and -a didn't warn.
class TestSmallHoldingWithMaterialBasis(unittest.TestCase):
    _PURCHASE: InputRow = ["2024-03-01T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 0.00000000001, 1000000000000.0, "", "", "", "b1", ""]
    _SALE: InputRow = ["2026-03-01T15:00Z", "Coinbase", "Bob", "", "", "Sell", "B1", 0.00000000001, 1000000000000.0, 0.0, "", "", "s1", ""]

    def _run(self, name: str, arguments: Sequence[str], out_rows: List[InputRow]) -> RP2Run:
        output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path(name)
        command: List[str] = ["rp2_us", "-m", "fifo", *arguments]
        return run_rp2(output_dir, [self._PURCHASE], out_rows, [], command=command, other_asset_2_in_rows={"B2": [_B2_PURCHASE]})

    # A report that ends in 2025 reaches the switch and allocates the coins there, like a report that ends in 2026: the two opening
    # allocation reports are the same, except for the end of the report in the legend.
    def test_report_that_ends_after_the_switch(self) -> None:
        run_2025: RP2Run = self._run("small_holding_until_2025", ["-t", "2025-12-31"], [self._SALE])
        run_2026: RP2Run = self._run("small_holding_until_2026", ["-t", "2026-12-31"], [self._SALE])
        want_assets: List[str] = ["B1"]
        for run_result in (run_2025, run_2026):
            self.assertEqual(run_result.returncode, 0, msg=run_result.output)
            self.assertIn("INFO: B1: universal application before 2025, per-wallet application from 2025", run_result.output)
            self.assertEqual(_get_allocated_assets(run_result), want_assets)
        for sheet in ("Summary", "Wallets", "Unused Lots", "Allocation"):
            with self.subTest(sheet=sheet):
                rows_2025: Optional[List[List[str]]] = read_sheet_rows(run_2025.get_report_path("opening_allocation"), sheet)
                self.assertIsNotNone(rows_2025)
                self.assertEqual(rows_2025, read_sheet_rows(run_2026.get_report_path("opening_allocation"), sheet))

    # With -a B1 the report ends on March 1st, 2024, the last transaction of B1, while the coins are still held: RP2 warns, as it does for
    # an ordinary holding (see TestReportEnd).
    def test_selected_asset(self) -> None:
        run_result: RP2Run = self._run("small_holding_selected", ["-a", "B1"], [])
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        self.assertIn(
            "WARNING: B1: the report ends on 2024-03-01, the date of the last transaction of B1 (with -a and without -t), before per-wallet "
            "application starts on 2025-01-01, and 0.00000000001 B1 are still held then: this report uses universal application only.",
            run_result.output,
        )


if __name__ == "__main__":
    unittest.main()
