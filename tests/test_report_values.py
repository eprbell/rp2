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

# The values that LibreOffice computes from the formulas of the Open Positions report (see spreadsheet_values.py), after the user enters
# prices in its Input sheet: the golden files compare the formulas only as text.

import shutil
import subprocess
import unittest
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from input_file_common import HEADER_SECTIONS, ROOT_PATH, InputRow
from ods_diff import enter_input_prices, write_ods_input
from spreadsheet_values import LIBREOFFICE_SKIP_REASON, get_number, recalculate

_IN_HEADER: InputRow = ["Timestamp", "Exchange", "Holder", "", "", "Type", "Asset", "Crypto In", "Spot Price", "", "", "", "Unique ID", "Notes"]
_OUT_HEADER: InputRow = ["Timestamp", "Exchange", "Holder", "", "", "Type", "Asset", "Crypto Out", "Spot Price", "Crypto Fee", "", "", "Unique ID", "Notes"]
# The text of the Input sheet that asks for a price.
_ENTER_PRICE: str = "Enter asset value"


# A purchase of crypto_in units of asset at spot_price, on Coinbase for Bob and on Kraken for Alice.
def _purchase(asset: str, holder: str, crypto_in: float, spot_price: float) -> InputRow:
    exchange: str = "Coinbase" if holder == "Bob" else "Kraken"
    return ["2024-03-01T12:00Z", exchange, holder, "", "", "Buy", asset, crypto_in, spot_price, "", "", "", f"{asset} {holder}", ""]


# A sale of crypto_out units of asset at spot_price, on Coinbase for Bob.
def _sale(asset: str, crypto_out: float, spot_price: float) -> InputRow:
    return ["2024-06-01T12:00Z", "Coinbase", "Bob", "", "", "Sell", asset, crypto_out, spot_price, 0.0, "", "", f"{asset} sale", ""]


class TestOpenPositionsValues(unittest.TestCase):
    def setUp(self) -> None:
        if LIBREOFFICE_SKIP_REASON is not None:
            self.skipTest(LIBREOFFICE_SKIP_REASON)
        self.maxDiff = None  # pylint: disable=invalid-name
        self._output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path(self._testMethodName)
        shutil.rmtree(self._output_dir, ignore_errors=True)
        self._output_dir.mkdir(parents=True)

    # Writes the Open Positions report of the given rows (by asset: the IN rows, then the OUT rows), enters the given prices in its Input
    # sheet (the other assets keep "Enter asset value") and returns the values of its sheets, recalculated by LibreOffice.
    def _get_values(self, asset_2_rows: Dict[str, Tuple[List[InputRow], List[InputRow]]], asset_2_price: Dict[str, float]) -> Dict[str, List[List[str]]]:
        sheets: Dict[str, List[InputRow]] = {}
        for asset, (in_rows, out_rows) in asset_2_rows.items():
            sheet: List[InputRow] = [["IN"], _IN_HEADER, *in_rows, ["TABLE END"]]
            if out_rows:
                sheet.extend([["OUT"], _OUT_HEADER, *out_rows, ["TABLE END"]])
            sheets[asset] = sheet
        write_ods_input(self._output_dir / Path("input.ods"), sheets)
        general_section: str = (
            f"[general]\nassets = {', '.join(asset_2_rows)}\nexchanges = Coinbase, Kraken\nholders = Alice, Bob\ngenerators = open_positions\n"
        )
        (self._output_dir / Path("config.ini")).write_text(general_section + HEADER_SECTIONS, encoding="utf-8")
        report_dir: Path = self._output_dir / Path("reports")
        result: subprocess.CompletedProcess[str] = subprocess.run(
            [
                "rp2_us",
                "-m",
                "fifo",
                "-t",
                "2024-12-31",
                "-o",
                str(report_dir),
                "-p",
                "values_",
                str(self._output_dir / Path("config.ini")),
                str(self._output_dir / Path("input.ods")),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        priced_path: Path = self._output_dir / Path("priced.ods")
        entered: Dict[str, float] = enter_input_prices(report_dir / Path("values_fifo_open_positions.ods"), priced_path, asset_2_price, _ENTER_PRICE)
        self.assertEqual(entered, asset_2_price)
        return recalculate(priced_path, self._output_dir)

    # The total rows of a sheet, by holder ("" for the Grand Total), with the cells of the given columns (0-based).
    @staticmethod
    def _get_totals(rows: List[List[str]], columns: List[int]) -> Dict[str, List[str]]:
        result: Dict[str, List[str]] = {}
        for row in rows:
            if row and row[0] in ("Total", "Grand Total"):
                result[row[1] if row[0] == "Total" else ""] = [row[column] for column in columns]
        return result

    # The values of the given cells, as numbers (None for an error).
    @staticmethod
    def _get_numbers(values: List[str]) -> List[Optional[float]]:
        return [None if number is None else round(number, 6) for number in (get_number(value) for value in values)]

    # Bob holds B1 and B2, which have no price yet, and Alice holds B3 and B4, which have one: Alice's totals are numbers. Value: 3 * $250 +
    # 4 * $350 = $2,150; gain: $2,150 - $1,800 = $350, or 19.44%. Bob's totals can't be computed yet (#VALUE!), and neither can the Grand Total.
    # With SUMPRODUCT((B$4:B$7=B8)*H$4:H$7), which multiplied every row, Alice's totals were #VALUE! too (C01).
    def test_partial_prices(self) -> None:
        values: Dict[str, List[List[str]]] = self._get_values(
            {
                "B1": ([_purchase("B1", "Bob", 1, 100)], []),
                "B2": ([_purchase("B2", "Bob", 2, 50)], []),
                "B3": ([_purchase("B3", "Alice", 3, 200)], []),
                "B4": ([_purchase("B4", "Alice", 4, 300)], []),
            },
            {"B3": 250, "B4": 350},
        )
        # The cost basis, value, gain/loss and gain/loss % columns of the two sheets.
        for sheet, columns in (("Asset", [4, 7, 8, 9]), ("Asset - Exchange", [5, 8, 9, 10])):
            with self.subTest(sheet=sheet):
                totals: Dict[str, List[str]] = self._get_totals(values[sheet], columns)
                alice_totals: List[Optional[float]] = [1800, 2150, 350, round(350 / 1800, 6)]
                self.assertEqual(self._get_numbers(totals["Alice"]), alice_totals)
                # Bob's cost basis is $200; his value, gain/loss and gain/loss %, and those of the Grand Total, can't be computed yet.
                bob_cost_basis: List[Optional[float]] = [200]
                self.assertEqual(self._get_numbers(totals["Bob"][:1]), bob_cost_basis)
                errors: List[str] = ["#VALUE!", "#VALUE!", "#VALUE!"]
                self.assertEqual(totals["Bob"][1:], errors)
                self.assertEqual(totals[""][1:], errors)

    # Asset names that a lookup reads as patterns: in LibreOffice ~ escapes the next character, and * and ? are wildcards. Each asset gets the
    # price entered in its own row of the Input sheet. When the price formula looked the asset up by name (VLOOKUP(A4;$Input.A:B;2;0)), B~1
    # got the price of B1: $30,000 instead of $5 (REP-2).
    def test_asset_names_with_wildcards(self) -> None:
        asset_2_price: Dict[str, float] = {"B1": 30000, "B~1": 5, "B*": 7, "B?1": 9, "B'1\"x": 11}
        values: Dict[str, List[List[str]]] = self._get_values({asset: ([_purchase(asset, "Bob", 1, 1)], []) for asset in asset_2_price}, asset_2_price)
        for sheet, price_column in (("Asset", 6), ("Asset - Exchange", 7)):
            with self.subTest(sheet=sheet):
                # The data rows follow the title and the 2 header rows.
                prices: Dict[str, Optional[float]] = {row[0]: get_number(row[price_column]) for row in values[sheet][3:] if row and row[0] in asset_2_price}
                self.assertEqual(prices, asset_2_price)

    # A report without open positions (Bob bought 1 B1 and sold it): its sheets have no data rows and no total rows. Before, each sheet had a
    # Grand Total row, whose sums covered a reversed range that includes the total row itself (=SUM(E$4:E$3)): LibreOffice showed Err:522
    # (REP-8). No cell is an error.
    def test_empty_report(self) -> None:
        values: Dict[str, List[List[str]]] = self._get_values({"B1": ([_purchase("B1", "Bob", 1, 100)], [_sale("B1", 1, 150)])}, {})
        for sheet in ("Asset", "Asset - Exchange"):
            with self.subTest(sheet=sheet):
                # The title and the 2 header rows, then nothing.
                rows_after_header: List[List[str]] = [row for row in values[sheet][3:] if any(row)]
                no_rows: List[List[str]] = []
                self.assertEqual(rows_after_header, no_rows)
                errors: List[str] = [cell for row in values[sheet] for cell in row if cell.startswith(("#", "Err:"))]
                no_errors: List[str] = []
                self.assertEqual(errors, no_errors)


if __name__ == "__main__":
    unittest.main()
