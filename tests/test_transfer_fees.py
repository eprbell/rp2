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

# R20 of the second review of eprbell/rp2#155: the fee of a transfer (crypto_sent - crypto_received) is a disposal of its coins, also when
# its fiat value rounds to zero with RP2Decimal's 13 decimals, e.g. the fee of a token whose price collapsed. Its cost basis is then a loss.
# The tests run RP2 on input files. Their example: 1 coin bought at $100,000 and sent from Coinbase to Kraken when it's worth
# $0.00000000001, with a fee of 0.004 coins. The fee is worth $0.00000000000004, which is zero for RP2Decimal, and its coins cost $400.
# Before (and in RP2 1.7.2), such a transfer wasn't taxable: the $400 loss wasn't reported. Universal application left the fee coins in
# their lot, so their cost basis went to the coins still held, and when no wallet held the coin anymore the Open Positions report stopped
# with "KeyError: 'B1'", in every country. The Japanese tax report, which lists every transfer with a fee, stopped with "ValueError: invalid
# value: None" when the fee was worth nothing in yen, whether or not the coin was still held.

import unittest
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

from input_file_common import ROOT_PATH, US_COUNTRY_SECTION, InputRow, RP2Run, run_rp2
from ods_diff import ReportCell, read_sheet_cells

_PURCHASE: InputRow = ["2023-01-10T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 1.0, 100000.0, "", "", "", "i1", ""]
_TRANSFER: InputRow = ["2023-02-01T15:00Z", "Coinbase", "Bob", "Kraken", "Bob", "", "B1", 1.0, 0.00000000001, "", 0.996, "", "t1", ""]
_SALE: InputRow = ["2023-03-01T15:00Z", "Kraken", "Bob", "", "", "Sell", "B1", 0.996, 0.00000000001, 0.0, "", "", "o1", ""]


# The same transaction in another year: the year is the first 4 characters of the timestamp.
def _in_year(row: InputRow, year: int) -> InputRow:
    return [f"{year}{str(row[0])[4:]}", *row[1:]]


# A number of a report as text with 2 decimals (the reports show some values with more digits than they have: e.g. -399.9999999999999).
def _cents(cell: ReportCell) -> str:
    return f"{float(cell.text):.2f}"


# The disposals of a sheet of the US tax report (Capital Gains or Investment Expenses): units, acquisition date, sale date, proceeds, cost
# basis and gain or loss.
def _get_dated_disposals(run_result: RP2Run, sheet: str) -> List[List[str]]:
    rows: List[List[ReportCell]] = read_sheet_cells(run_result.get_report_path("tax_report_us"), sheet) or []
    return [
        [cells[0].text, cells[2].text, cells[3].text, _cents(cells[4]), _cents(cells[5]), _cents(cells[8])]
        for cells in rows
        if len(cells) > 8 and cells[1].text == "B1"
    ]


# What each wallet holds at the end, from the Asset - Exchange sheet of the Open Positions report: holder, exchange, units, cost basis per
# unit and cost basis.
def _get_wallet_positions(run_result: RP2Run) -> List[List[str]]:
    rows: List[List[ReportCell]] = read_sheet_cells(run_result.get_report_path("open_positions"), "Asset - Exchange") or []
    return [[cells[column].text for column in (1, 2, 3, 4, 5)] for cells in rows if cells[0].text == "B1"]


class TestTransferFeeWorthNothing(unittest.TestCase):
    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name

    def _run(self, name: str, in_rows: List[InputRow], out_rows: List[InputRow], intra_rows: List[InputRow], per_wallet: bool = False) -> RP2Run:
        return run_rp2(ROOT_PATH / Path("output") / Path(self.__module__) / Path(name), in_rows, out_rows, intra_rows, per_wallet=per_wallet)

    # The disposals of a sheet of the US tax report (Capital Gains or Investment Expenses): units, proceeds, cost basis and gain or loss.
    @staticmethod
    def _get_disposals(run_result: RP2Run, sheet: str) -> List[List[str]]:
        rows: List[List[ReportCell]] = read_sheet_cells(run_result.get_report_path("tax_report_us"), sheet) or []
        return [[cells[0].text, _cents(cells[4]), _cents(cells[5]), _cents(cells[8])] for cells in rows if len(cells) > 8 and cells[1].text == "B1"]

    # The example, with the rest of the coin sold: the fee is a $400 loss (Investment Expenses), with both universal application (2023) and
    # per-wallet application (2025). Before, universal application stopped with "KeyError: 'B1'" and per-wallet application didn't report
    # the fee.
    def test_fee_worth_nothing_is_a_loss(self) -> None:
        for year, per_wallet in ((2023, False), (2025, True)):
            with self.subTest(year=year, per_wallet=per_wallet):
                run_result = self._run(
                    f"fee_worth_nothing_{year}",
                    [_in_year(_PURCHASE, year)],
                    [_in_year(_SALE, year)],
                    [_in_year(_TRANSFER, year)],
                    per_wallet=per_wallet,
                )
                self.assertEqual(run_result.returncode, 0, msg=run_result.output)
                want_fees: List[List[str]] = [["0.004", "0.00", "400.00", "-400.00"]]
                self.assertEqual(self._get_disposals(run_result, "Investment Expenses"), want_fees)
                want_sales: List[List[str]] = [["0.996", "0.00", "99600.00", "-99600.00"]]
                self.assertEqual(self._get_disposals(run_result, "Capital Gains"), want_sales)

    # The example without the sale, and with 1 more coin bought at $100,000 with the first one: the Open Positions report shows the 1.996
    # coins left at their cost of $100,000 per unit, in both wallets. Before, they cost $100,200.40 per unit ($200,000 for 1.996 coins):
    # the $400 of the fee coins were added to them.
    def test_open_positions_after_a_fee_worth_nothing(self) -> None:
        purchase: InputRow = [*_PURCHASE[:7], 2.0, *_PURCHASE[8:]]
        run_result = self._run("open_positions_after_a_fee_worth_nothing", [purchase], [], [_TRANSFER])
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        # Holder, exchange, units, cost basis per unit and cost basis of each wallet.
        rows: List[List[ReportCell]] = read_sheet_cells(run_result.get_report_path("open_positions"), "Asset - Exchange") or []
        positions: List[List[str]] = [[cells[column].text for column in (1, 2, 3, 4, 5)] for cells in rows if cells[0].text == "B1"]
        want_positions: List[List[str]] = [["Bob", "Coinbase", "1.0", "100000.0", "100000.0"], ["Bob", "Kraken", "0.996", "100000.0", "99600.0"]]
        self.assertEqual(positions, want_positions)
        want_fees: List[List[str]] = [["0.004", "0.00", "400.00", "-400.00"]]
        self.assertEqual(self._get_disposals(run_result, "Investment Expenses"), want_fees)

    # The example, with the rest of the coin sold, with universal application in every country: the run completes and writes the Open
    # Positions report. Before, it stopped with "KeyError: 'B1'" in that report.
    def test_fee_worth_nothing_in_every_country(self) -> None:
        # The command of each country, and the environment variables it needs.
        commands: List[Tuple[Sequence[str], Dict[str, str]]] = [
            (["rp2_us", "-m", "fifo"], {}),
            (["rp2_es"], {}),
            (["rp2_ie"], {}),
            (["rp2_generic", "-m", "fifo"], {"CURRENCY_CODE": "eur", "LONG_TERM_CAPITAL_GAINS": "365"}),
            (["rp2_jp", "-g", "en"], {}),
        ]
        for command, environment in commands:
            with self.subTest(command=command[0]):
                run_result = run_rp2(
                    ROOT_PATH / Path("output") / Path(self.__module__) / Path(f"every_country_{command[0]}"),
                    [_PURCHASE],
                    [_SALE],
                    [_TRANSFER],
                    per_wallet=False,
                    command=command,
                    environment=environment,
                )
                self.assertEqual(run_result.returncode, 0, msg=run_result.output)
                self.assertTrue(run_result.get_report_path("open_positions").exists())

    # The Japanese tax report lists the fee as sold for its value in yen, which rounds to 0. The example without the sale, with 2 coins
    # bought: the Open Positions report didn't stop before, but the Japanese tax report stopped with "ValueError: invalid value: None"
    # (RP2 1.7.2 too).
    def test_fee_worth_nothing_in_the_japanese_report(self) -> None:
        purchase: InputRow = [*_PURCHASE[:7], 2.0, *_PURCHASE[8:]]
        run_result = run_rp2(
            ROOT_PATH / Path("output") / Path(self.__module__) / Path("japanese_report"),
            [purchase],
            [],
            [_TRANSFER],
            per_wallet=False,
            command=["rp2_jp", "-g", "en"],
        )
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        # Client, type, purchased amount and value, sold amount and value of each row of the 2023 sheet of B1.
        rows: List[List[ReportCell]] = read_sheet_cells(run_result.get_report_path("tax_report_jp"), "B1_2023") or []
        transactions: List[List[str]] = [[cell.text for cell in cells[2:8]] for cells in rows[21:] if len(cells) > 7 and cells[3].text in ("BUY", "FEE")]
        want_transactions: List[List[str]] = [["Coinbase", "BUY", "2.0", "200000.0", "", ""], ["Transfer", "FEE", "", "", "0.004", "0"]]
        self.assertEqual(transactions, want_transactions)


# The example of the review (R20): 1 unit bought with $1,000 of cost basis, then 0.5 units sent and 0.499 received at $0.00000000001. The
# 0.001-unit fee is worth $0.00000000000001, which is zero for RP2Decimal, and costs $1.
_REVIEW_PURCHASE: InputRow = ["2025-01-10T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 1.0, 1000.0, "", "", "", "i1", ""]
_REVIEW_TRANSFER: InputRow = ["2025-02-01T15:00Z", "Coinbase", "Bob", "Kraken", "Bob", "", "B1", 0.5, 0.00000000001, "", 0.499, "", "t1", ""]
# The same transfer from Coinbase to Coinbase.
_REVIEW_SELF_TRANSFER: InputRow = [*_REVIEW_TRANSFER[:3], "Coinbase", *_REVIEW_TRANSFER[4:]]
# A sale in 2025: with it, a report of the example in 2024 reaches the switch to per-wallet application.
_REVIEW_SALE: InputRow = ["2025-03-01T15:00Z", "Kraken", "Bob", "", "", "Sell", "B1", 0.1, 2000.0, 0.0, "", "", "o1", ""]
# When 2 wallets hold units at the switch, the allocation of unused basis needs a rule.
_ALLOCATION_SECTION: str = US_COUNTRY_SECTION + "unused_basis_allocation_method = fifo\nunused_basis_allocation_wallet_order = Coinbase/Bob, Kraken/Bob\n"


# The example of the review on both sides of the switch, and with self-transfers: the fee is a $1 loss, and the units and the cost basis
# left are 0.999 units at $1,000 per unit, also through the allocation at the switch.
class TestReviewExampleOfFeeWorthNothing(unittest.TestCase):
    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name

    def _run(self, name: str, in_rows: List[InputRow], out_rows: List[InputRow], intra_rows: List[InputRow], per_wallet: bool, country_section: str) -> RP2Run:
        output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path(name)
        return run_rp2(output_dir, in_rows, out_rows, intra_rows, per_wallet=per_wallet, country_section=country_section)

    # The example in 2024, before the switch, and a sale of 0.1 units in 2025. Universal application reports the $1 loss in 2024 and
    # leaves 0.999 units in the lot, which the allocation at the switch gives to the wallets with their $999 of cost basis (0.5 units to
    # Coinbase, 0.499 to Kraken). Before, universal application left the fee units in the lot and the computation stopped with "Total wallet
    # balance (0.99900000000) doesn't match unused lot amount (1.00000000000) at the switch to per-wallet application".
    def test_before_the_switch(self) -> None:
        run_result = self._run(
            "review_example_before_the_switch",
            [_in_year(_REVIEW_PURCHASE, 2024)],
            [_REVIEW_SALE],
            [_in_year(_REVIEW_TRANSFER, 2024)],
            per_wallet=True,
            country_section=_ALLOCATION_SECTION,
        )
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        want_fees: List[List[str]] = [["0.001", "01/10/2024", "02/01/2024", "0.00", "1.00", "-1.00"]]
        self.assertEqual(_get_dated_disposals(run_result, "Investment Expenses"), want_fees)
        want_sales: List[List[str]] = [["0.1", "01/10/2024", "03/01/2025", "200.00", "100.00", "100.00"]]
        self.assertEqual(_get_dated_disposals(run_result, "Capital Gains"), want_sales)
        # The Summary sheet of the opening allocation report: unused and allocated units, then unused and allocated cost basis.
        summary_rows: List[List[ReportCell]] = read_sheet_cells(run_result.get_report_path("opening_allocation"), "Summary") or []
        summary: List[List[str]] = [[cells[column].text for column in (8, 9, 11, 12)] for cells in summary_rows if cells[0].text == "B1"]
        want_summary: List[List[str]] = [["0.999", "0.999", "999.0", "999.0"]]
        self.assertEqual(summary, want_summary)
        want_positions: List[List[str]] = [["Bob", "Coinbase", "0.5", "1000.0", "500.0"], ["Bob", "Kraken", "0.399", "1000.0", "399.0"]]
        self.assertEqual(_get_wallet_positions(run_result), want_positions)

    # The example in 2025, after the switch: per-wallet application reports the $1 loss. Before, the fee units left the wallet without a
    # gain/loss.
    def test_after_the_switch(self) -> None:
        run_result = self._run(
            "review_example_after_the_switch", [_REVIEW_PURCHASE], [], [_REVIEW_TRANSFER], per_wallet=True, country_section=US_COUNTRY_SECTION
        )
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        want_fees: List[List[str]] = [["0.001", "01/10/2025", "02/01/2025", "0.00", "1.00", "-1.00"]]
        self.assertEqual(_get_dated_disposals(run_result, "Investment Expenses"), want_fees)
        want_positions: List[List[str]] = [["Bob", "Coinbase", "0.5", "1000.0", "500.0"], ["Bob", "Kraken", "0.499", "1000.0", "499.0"]]
        self.assertEqual(_get_wallet_positions(run_result), want_positions)

    # The example as a self-transfer (from Coinbase to Coinbase): the fee is a $1 loss with universal application (2023), before the switch
    # (2024, with a sale of 0.1 units in 2025) and after it (2025), and Coinbase keeps the units left at $1,000 per unit. Before, the loss
    # wasn't reported: universal application gave the 0.999 units of 2023 the cost basis of the whole unit, $1,000, and the computation of
    # 2024 stopped at the switch ("Total wallet balance (0.99900000000) doesn't match unused lot amount (1.00000000000)").
    def test_self_transfer(self) -> None:
        coinbase_sale: InputRow = [_REVIEW_SALE[0], "Coinbase", *_REVIEW_SALE[2:]]
        # Year, per-wallet application, sales, the expected fees and sales, and what Coinbase holds at the end.
        cases: List[Tuple[int, bool, List[InputRow], List[List[str]], List[List[str]]]] = [
            (2023, False, [], [], [["Bob", "Coinbase", "0.999", "1000.0", "999.0"]]),
            (
                2024,
                True,
                [coinbase_sale],
                [["0.1", "01/10/2024", "03/01/2025", "200.00", "100.00", "100.00"]],
                [["Bob", "Coinbase", "0.899", "1000.0", "899.0"]],
            ),
            (2025, True, [], [], [["Bob", "Coinbase", "0.999", "1000.0", "999.0"]]),
        ]
        for year, per_wallet, sales, want_sales, want_positions in cases:
            with self.subTest(year=year):
                run_result = self._run(
                    f"review_example_self_transfer_{year}",
                    [_in_year(_REVIEW_PURCHASE, year)],
                    sales,
                    [_in_year(_REVIEW_SELF_TRANSFER, year)],
                    per_wallet=per_wallet,
                    country_section=US_COUNTRY_SECTION,
                )
                self.assertEqual(run_result.returncode, 0, msg=run_result.output)
                want_fees: List[List[str]] = [["0.001", f"01/10/{year}", f"02/01/{year}", "0.00", "1.00", "-1.00"]]
                self.assertEqual(_get_dated_disposals(run_result, "Investment Expenses"), want_fees)
                self.assertEqual(_get_dated_disposals(run_result, "Capital Gains"), want_sales)
                self.assertEqual(_get_wallet_positions(run_result), want_positions)


if __name__ == "__main__":
    unittest.main()
