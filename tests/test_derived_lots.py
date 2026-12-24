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

# R19 and R32 of the second review of eprbell/rp2#155: the lots that per-wallet application derives from other lots keep the units and the
# cost basis they get. A derived lot is an artificial InTransaction with part of the units of another lot (see
# InTransaction.create_derived_lot()): a transfer creates one in the destination wallet for each lot it moves, and the allocation of unused
# basis at the switch creates one in a wallet for each piece of a lot. Universal application creates no derived lots.
# - R19: the input can state the total cost of a purchase (fiat_in_with_fee) and it can differ from fiat_in_no_fee + fiat_fee: universal
#   application uses it as cost basis. Before, a derived lot recomputed its total from the other two values and lost the difference: e.g.
#   1 unit bought at $100 with a stated total of $101, moved to another wallet (or allocated at the switch) and sold at $200 had a $100
#   gain, where universal application has a $99 gain.
# - R32: a derived lot can cost less than RP2Decimal's 13 decimals, which compare its value equal to zero: e.g. 0.000000001 units of a lot
#   bought at $0.00001 per unit cost $0.00000000000001. Before, such a lot stopped the computation with "Parameter 'fiat_in_no_fee' has zero
#   value", a check meant for the values of the input, which didn't say which lot caused it.

import unittest
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import List, Optional, Tuple

from input_file_common import ROOT_PATH, InputRow, RP2Run, run_rp2
from ods_diff import ReportCell, read_sheet_cells

from rp2.account import Account
from rp2.configuration import Configuration
from rp2.in_transaction import InTransaction
from rp2.intra_transaction import IntraTransaction
from rp2.plugin.country.us import US
from rp2.rp2_decimal import RP2Decimal
from rp2.rp2_error import RP2ValueError

_KRAKEN: Account = Account("Kraken", "Bob")
_TRANSFER_TIMESTAMP: datetime = datetime(2025, 2, 1, 15, tzinfo=timezone.utc)


# The exact value of a decimal: RP2Decimal compares values rounded to 13 decimals, so for it 0.00000000000001 and 0.00000000000002 are
# equal, and equal to zero.
def _exact(value: RP2Decimal) -> Decimal:
    return Decimal(value)


# InTransaction.create_derived_lot() and the checks of the InTransaction constructor.
class TestDerivedLotValues(unittest.TestCase):
    _configuration: Configuration

    @classmethod
    def setUpClass(cls) -> None:
        cls._configuration = Configuration("./config/test_data.ini", US())

    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name

    # A purchase of 1 unit of B1 on Coinbase, in row 3 of the B1 input sheet.
    def _purchase(
        self,
        spot_price: str,
        fiat_in_no_fee: Optional[str] = None,
        fiat_in_with_fee: Optional[str] = None,
        fiat_fee: Optional[str] = None,
        unique_id: Optional[str] = "i1",
    ) -> InTransaction:
        return InTransaction(
            self._configuration,
            "2025-01-10T15:00:00+00:00",
            "B1",
            "Coinbase",
            "Bob",
            "Buy",
            RP2Decimal(spot_price),
            RP2Decimal("1"),
            fiat_in_no_fee=RP2Decimal(fiat_in_no_fee) if fiat_in_no_fee else None,
            fiat_in_with_fee=RP2Decimal(fiat_in_with_fee) if fiat_in_with_fee else None,
            fiat_fee=RP2Decimal(fiat_fee) if fiat_fee else None,
            row=3,
            unique_id=unique_id,
        )

    # A transfer of 1 unit of B1 from Coinbase to Kraken, in row 11 of the B1 input sheet: the origin of the lots it creates in Kraken.
    def _transfer(self, unique_id: Optional[str]) -> IntraTransaction:
        return IntraTransaction(
            self._configuration,
            _TRANSFER_TIMESTAMP.isoformat(),
            "B1",
            "Coinbase",
            "Bob",
            "Kraken",
            "Bob",
            RP2Decimal("100"),
            RP2Decimal("1"),
            RP2Decimal("1"),
            row=11,
            unique_id=unique_id,
        )

    # 0.000000001 units of a lot of 1 unit bought at $0.00001 with a $0.00002 fee cost $0.00000000000001 plus a $0.00000000000002 fee: the
    # derived lot keeps these values, although RP2Decimal sees them as zero.
    def test_tiny_piece_keeps_its_units_and_basis(self) -> None:
        purchase = self._purchase("0.00001", fiat_fee="0.00002")
        lot = InTransaction.create_derived_lot(purchase, RP2Decimal("0.000000001"), _TRANSFER_TIMESTAMP, _KRAKEN, self._transfer("t1"), "Transfer t1")
        self.assertEqual(_exact(lot.crypto_in), Decimal("1E-9"))
        self.assertEqual(_exact(lot.fiat_in_no_fee), Decimal("1E-14"))
        self.assertEqual(_exact(lot.fiat_fee), Decimal("2E-14"))
        self.assertEqual(_exact(lot.fiat_in_with_fee), Decimal("3E-14"))
        # The rest of the lot: its wallet, the instant of the transfer, the price and acquisition date of the purchase and the link to it.
        self.assertEqual(lot.exchange, "Kraken")
        self.assertEqual(lot.holder, "Bob")
        self.assertEqual(lot.timestamp, _TRANSFER_TIMESTAMP)
        self.assertEqual(lot.cost_basis_timestamp, purchase.timestamp)
        self.assertEqual(lot.spot_price, purchase.spot_price)
        self.assertIs(lot.from_lot, purchase)
        self.assertRegex(lot.unique_id, r"^t1/-\d+$")
        self.assertEqual(lot.notes, "Transfer t1")
        self.assertFalse(lot.is_taxable())

    # R19: the input can state the total cost of a purchase (fiat_in_with_fee), different from fiat_in_no_fee + fiat_fee. A derived lot keeps
    # its share of that total. Example: 0.4 units of a lot of 1 unit bought at $100 with a stated total of $101 cost $40.40, of which $40 is
    # fiat_in_no_fee. Before, the derived lot recomputed its total as $40 plus no fee.
    def test_stated_total_is_prorated(self) -> None:
        purchase = self._purchase("100", fiat_in_with_fee="101")
        lot = InTransaction.create_derived_lot(purchase, RP2Decimal("0.4"), _TRANSFER_TIMESTAMP, _KRAKEN, self._transfer("t1"), "")
        self.assertEqual(_exact(lot.fiat_in_with_fee), Decimal("40.4"))
        self.assertEqual(_exact(lot.fiat_in_no_fee), Decimal("40"))
        self.assertEqual(_exact(lot.fiat_fee), Decimal("0"))

    # The derived lots of a lot add up to it, in units and in each fiat value. Example: 1 unit bought at $0.00001 with a $0.00002 fee, split
    # into 0.000000001 and 0.999999999 units.
    def test_pieces_add_up_to_their_lot(self) -> None:
        # Spot price, fee and stated total of the purchase, and the units of its pieces.
        cases: List[Tuple[str, Optional[str], Optional[str], List[str]]] = [
            ("100", "1", None, ["0.4", "0.6"]),
            ("100", None, "101", ["0.4", "0.6"]),
            ("0.00001", "0.00002", None, ["0.000000001", "0.999999999"]),
            ("100", "1", None, ["0.25", "0.000000001", "0.749999999"]),
        ]
        for spot_price, fiat_fee, fiat_in_with_fee, amounts in cases:
            with self.subTest(spot_price=spot_price, fiat_fee=fiat_fee, fiat_in_with_fee=fiat_in_with_fee, amounts=amounts):
                purchase = self._purchase(spot_price, fiat_in_with_fee=fiat_in_with_fee, fiat_fee=fiat_fee)
                lots = [
                    InTransaction.create_derived_lot(purchase, RP2Decimal(amount), _TRANSFER_TIMESTAMP, _KRAKEN, self._transfer("t1"), "") for amount in amounts
                ]
                self.assertEqual(sum((_exact(lot.crypto_in) for lot in lots), Decimal(0)), _exact(purchase.crypto_in))
                self.assertEqual(sum((_exact(lot.fiat_in_no_fee) for lot in lots), Decimal(0)), _exact(purchase.fiat_in_no_fee))
                self.assertEqual(sum((_exact(lot.fiat_fee) for lot in lots), Decimal(0)), _exact(purchase.fiat_fee))
                self.assertEqual(sum((_exact(lot.fiat_in_with_fee) for lot in lots), Decimal(0)), _exact(purchase.fiat_in_with_fee))

    # The input checks of the fiat values (they can't be zero) don't apply to a derived lot: its values are a share of the values of a lot
    # that passed them, and they can be smaller than RP2Decimal's 13 decimals. Negative values are still errors.
    def test_input_checks_apply_to_input_lots_only(self) -> None:
        with self.assertRaisesRegex(RP2ValueError, "Parameter 'fiat_in_no_fee' has zero value"):
            InTransaction(
                self._configuration,
                "2025-01-10T15:00:00+00:00",
                "B1",
                "Coinbase",
                "Bob",
                "Buy",
                RP2Decimal("0.00001"),
                RP2Decimal("0.000000001"),
                fiat_in_no_fee=RP2Decimal("1E-14"),
            )
        purchase = self._purchase("0.00001")
        lot = InTransaction(
            self._configuration,
            "2025-02-01T15:00:00+00:00",
            "B1",
            "Kraken",
            "Bob",
            "Buy",
            RP2Decimal("0.00001"),
            RP2Decimal("0.000000001"),
            fiat_in_no_fee=RP2Decimal("1E-14"),
            fiat_in_with_fee=RP2Decimal("1E-14"),
            from_lot=purchase,
        )
        self.assertEqual(_exact(lot.fiat_in_no_fee), Decimal("1E-14"))
        self.assertEqual(_exact(lot.fiat_in_with_fee), Decimal("1E-14"))
        with self.assertRaisesRegex(RP2ValueError, "Parameter 'fiat_in_no_fee' has non-positive value -0.01"):
            InTransaction(
                self._configuration,
                "2025-02-01T15:00:00+00:00",
                "B1",
                "Kraken",
                "Bob",
                "Buy",
                RP2Decimal("0.00001"),
                RP2Decimal("0.000000001"),
                fiat_in_no_fee=RP2Decimal("-0.01"),
                from_lot=purchase,
            )
        with self.assertRaisesRegex(RP2ValueError, "Parameter 'fiat_in_with_fee' has non-positive value -0.01"):
            InTransaction(
                self._configuration,
                "2025-02-01T15:00:00+00:00",
                "B1",
                "Kraken",
                "Bob",
                "Buy",
                RP2Decimal("0.00001"),
                RP2Decimal("0.000000001"),
                fiat_in_with_fee=RP2Decimal("-0.01"),
                from_lot=purchase,
            )

    # A derived lot doesn't repeat the warnings of the lot it comes from. Example: a purchase whose fiat_in_no_fee ($90) isn't
    # crypto_in * spot_price ($100): its warning is logged when it's read, not again for each wallet that gets some of its units. The same
    # for a stated total ($101) that isn't fiat_in_no_fee + fiat_fee ($100).
    def test_derived_lots_dont_repeat_the_warnings(self) -> None:
        for fiat_in_no_fee, fiat_in_with_fee, warning in (
            ("90", None, r"crypto_in \* spot_price != fiat_in_no_fee"),
            (None, "101", r"fiat_in_with_fee != fiat_in_no_fee \+ fiat_fee"),
        ):
            with self.subTest(warning=warning):
                with self.assertLogs(level="WARNING") as log:
                    purchase = self._purchase("100", fiat_in_no_fee=fiat_in_no_fee, fiat_in_with_fee=fiat_in_with_fee)
                self.assertEqual(len(log.output), 1)
                self.assertRegex(log.output[0], warning)
                with self.assertNoLogs(level="WARNING"):
                    InTransaction.create_derived_lot(purchase, RP2Decimal("0.5"), _TRANSFER_TIMESTAMP, _KRAKEN, self._transfer("t1"), "")

    # An error names the wallet and the instant of the derived lot, and the lot that it comes from (its unique id, wallet and input row).
    # Example: 1.5 units of a lot of 1 unit.
    def test_errors_name_the_source_lot(self) -> None:
        purchase = self._purchase("100")
        for amount, error in (("1.5", "Parameter 'amount' has value 1.5, more than the 1 B1 of the lot"), ("0", "Parameter 'amount' has zero value")):
            with self.subTest(amount=amount):
                with self.assertRaises(RP2ValueError) as raised:
                    InTransaction.create_derived_lot(purchase, RP2Decimal(amount), _TRANSFER_TIMESTAMP, _KRAKEN, self._transfer("t1"), "")
                self.assertEqual(
                    raised.exception.message,
                    f"B1: cannot create a lot of {amount} B1 in Kraken/Bob at 2025-02-01 15:00:00+00:00 from lot i1 of Coinbase/Bob "
                    f"(row 3 of the B1 input sheet): {error}",
                )
        # A derived lot is named by its own unique id and wallet, and the row of the input lot it comes from.
        moved = InTransaction.create_derived_lot(purchase, RP2Decimal("1"), _TRANSFER_TIMESTAMP, _KRAKEN, self._transfer("t1"), "")
        with self.assertRaises(RP2ValueError) as raised:
            InTransaction.create_derived_lot(moved, RP2Decimal("2"), _TRANSFER_TIMESTAMP, Account("BlockFi", "Bob"), self._transfer("t2"), "")
        self.assertEqual(
            raised.exception.message,
            f"B1: cannot create a lot of 2 B1 in BlockFi/Bob at 2025-02-01 15:00:00+00:00 from lot {moved.unique_id} of Kraken/Bob "
            "(from row 3 of the B1 input sheet): Parameter 'amount' has value 2, more than the 1 B1 of the lot",
        )
        # A lot without unique id is named by its wallet and input row.
        with self.assertRaises(RP2ValueError) as raised:
            InTransaction.create_derived_lot(self._purchase("100", unique_id=None), RP2Decimal("2"), _TRANSFER_TIMESTAMP, _KRAKEN, self._transfer("t1"), "")
        self.assertEqual(
            raised.exception.message,
            "B1: cannot create a lot of 2 B1 in Kraken/Bob at 2025-02-01 15:00:00+00:00 from lot of Coinbase/Bob (row 3 of the B1 input "
            "sheet): Parameter 'amount' has value 2, more than the 1 B1 of the lot",
        )
        # A lot created by a transfer without unique id is named after the transfer's row (C14 of the third review): before, it was "lot /-4
        # of Kraken/Bob".
        moved_by_transfer_without_id = InTransaction.create_derived_lot(purchase, RP2Decimal("1"), _TRANSFER_TIMESTAMP, _KRAKEN, self._transfer(None), "")
        with self.assertRaises(RP2ValueError) as raised:
            InTransaction.create_derived_lot(
                moved_by_transfer_without_id, RP2Decimal("2"), _TRANSFER_TIMESTAMP, Account("BlockFi", "Bob"), self._transfer("t2"), ""
            )
        self.assertEqual(
            raised.exception.message,
            f"B1: cannot create a lot of 2 B1 in BlockFi/Bob at 2025-02-01 15:00:00+00:00 from lot {moved_by_transfer_without_id.row} of the "
            "transfer in row 11 of the B1 input sheet, in Kraken/Bob (from row 3 of the B1 input sheet): Parameter 'amount' has value 2, more "
            "than the 1 B1 of the lot",
        )


# Derived lots through rp2_us, with input files.
class TestDerivedLotsThroughInput(unittest.TestCase):
    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name

    # Runs rp2_us with FIFO on the input of a test, with the country section of per-wallet application if per_wallet is True (see run_rp2()).
    def _run(self, name: str, in_rows: List[InputRow], out_rows: List[InputRow], intra_rows: List[InputRow], per_wallet: bool = True) -> RP2Run:
        return run_rp2(ROOT_PATH / Path("output") / Path(self.__module__) / Path(name), in_rows, out_rows, intra_rows, per_wallet=per_wallet)

    # What each wallet holds at the end, from the Asset - Exchange sheet of the open positions report: holder, exchange, units, cost basis
    # per unit and cost basis weight (the share of the total cost basis). The weight is computed with the exact cost basis, which the
    # report shows rounded.
    @staticmethod
    def _get_wallet_positions(run_result: RP2Run) -> List[List[str]]:
        rows: List[List[ReportCell]] = read_sheet_cells(run_result.get_report_path("open_positions"), "Asset - Exchange") or []
        return [[cells[column].text for column in (1, 2, 3, 4, 6)] for cells in rows if cells[0].text == "B1"]

    # A transfer of 0.000000001 units of a lot bought at $0.00001 per unit: the lot that Kraken gets costs $0.00000000000001. Before, rp2_us
    # stopped with "Parameter 'fiat_in_no_fee' has zero value". The open positions show that Kraken holds the units at the price of the
    # purchase, $0.00001 per unit, and that they are 0.000000001 of the total cost basis.
    def test_tiny_transfer(self) -> None:
        run_result = self._run(
            "tiny_transfer",
            [["2025-01-10T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 1.0, 0.00001, "", "", "", "i1", ""]],
            [],
            [["2025-02-01T15:00Z", "Coinbase", "Bob", "Kraken", "Bob", "", "B1", 0.000000001, 0.00001, "", 0.000000001, "", "t1", ""]],
        )
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        want: List[List[str]] = [["Bob", "Coinbase", "0.999999999", "1e-05", "0.999999999"], ["Bob", "Kraken", "1e-09", "1e-05", "1e-09"]]
        self.assertEqual(self._get_wallet_positions(run_result), want)

    # The allocation at the switch of a lot of 0.000000001 units bought in 2024 at $0.00001 per unit, which cost $0.00000000000001, then sold
    # in 2025. Before, rp2_us stopped with "Parameter 'fiat_in_no_fee' has zero value". The opening allocation report shows the piece of the
    # lot that Coinbase/Bob gets, at the price of the purchase, and the sale uses it.
    def test_tiny_allocation(self) -> None:
        run_result = self._run(
            "tiny_allocation",
            [["2024-01-10T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 0.000000001, 0.00001, "", "", "", "i1", ""]],
            [["2025-03-01T15:00Z", "Coinbase", "Bob", "", "", "Sell", "B1", 0.000000001, 0.00002, 0.0, "", "", "o1", ""]],
            [],
        )
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        # Exchange, holder, unique id and input row of the lot, acquisition date, units and cost basis per unit of each allocated piece.
        allocation_rows: List[List[ReportCell]] = read_sheet_cells(run_result.get_report_path("opening_allocation"), "Allocation") or []
        pieces: List[List[str]] = [[cell.text for cell in cells[1:8]] for cells in allocation_rows if cells[0].text == "B1"]
        want_pieces: List[List[str]] = [["Coinbase", "Bob", "i1", "3.0", "2024-01-10", "1e-09", "1e-05"]]
        self.assertEqual(pieces, want_pieces)
        # Units, acquisition date and sale date of each capital gain.
        gain_rows: List[List[ReportCell]] = read_sheet_cells(run_result.get_report_path("tax_report_us"), "Capital Gains") or []
        gains: List[List[str]] = [[cells[0].text, cells[2].text, cells[3].text] for cells in gain_rows if len(cells) > 3 and cells[1].text == "B1"]
        want_gains: List[List[str]] = [["1e-09", "01/10/2024", "03/01/2025"]]
        self.assertEqual(gains, want_gains)

    # A transfer that takes all of a lot of 0.000000001 units (with FIFO, the oldest lot first) and the rest from the next lot: Kraken gets
    # 0.000000001 units of the first purchase, which cost $0.00000000000001, and 0.499999999 units of the second. Before, rp2_us stopped with
    # "Parameter 'fiat_in_no_fee' has zero value". The cost basis weight of Kraken, 0.4999999995 ($0.000005 of $0.00001000000001), counts the
    # cost of the tiny lot.
    def test_tiny_piece_at_a_lot_boundary(self) -> None:
        run_result = self._run(
            "tiny_piece_at_a_lot_boundary",
            [
                ["2025-01-10T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 0.000000001, 0.00001, "", "", "", "i1", ""],
                ["2025-01-11T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 1.0, 0.00001, "", "", "", "i2", ""],
            ],
            [],
            [["2025-02-01T15:00Z", "Coinbase", "Bob", "Kraken", "Bob", "", "B1", 0.5, 0.00001, "", 0.5, "", "t1", ""]],
        )
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        want: List[List[str]] = [["Bob", "Coinbase", "0.500000001", "1e-05", "0.5000000005"], ["Bob", "Kraken", "0.5", "1e-05", "0.4999999995"]]
        self.assertEqual(self._get_wallet_positions(run_result), want)

    # The transfer of test_tiny_transfer in 2023, with universal application (no country section): it creates no derived lots, and rp2_us
    # completed before too.
    def test_tiny_transfer_in_universal_application(self) -> None:
        run_result = self._run(
            "tiny_transfer_universal",
            [["2023-01-10T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 1.0, 0.00001, "", "", "", "i1", ""]],
            [],
            [["2023-02-01T15:00Z", "Coinbase", "Bob", "Kraken", "Bob", "", "B1", 0.000000001, 0.00001, "", 0.000000001, "", "t1", ""]],
            per_wallet=False,
        )
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)

    # The capital gains of the US tax report: units, proceeds, cost basis and gain of each sale.
    @staticmethod
    def _get_capital_gains(run_result: RP2Run) -> List[List[str]]:
        rows: List[List[ReportCell]] = read_sheet_cells(run_result.get_report_path("tax_report_us"), "Capital Gains") or []
        return [[cells[column].text for column in (0, 4, 5, 8)] for cells in rows if len(cells) > 8 and cells[1].text == "B1"]

    # R19, the example of the review: 1 unit of B1 bought at $100 with a stated total (fiat_in_with_fee) of $101, moved to Kraken and sold
    # there at $200. The cost basis is $101 and the gain $99, as with universal application (the same transactions in 2023, without the
    # country section). Before, per-wallet application had a cost basis of $100 and a gain of $100: the lot that Kraken got lost the stated
    # total.
    def test_stated_total_after_a_transfer(self) -> None:
        for year, per_wallet in ((2025, True), (2023, False)):
            with self.subTest(year=year, per_wallet=per_wallet):
                run_result = self._run(
                    f"stated_total_after_a_transfer_{year}",
                    [[f"{year}-01-10T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 1.0, 100.0, "", 101.0, "", "i1", ""]],
                    [[f"{year}-03-01T15:00Z", "Kraken", "Bob", "", "", "Sell", "B1", 1.0, 200.0, 0.0, "", "", "o1", ""]],
                    [[f"{year}-02-01T15:00Z", "Coinbase", "Bob", "Kraken", "Bob", "", "B1", 1.0, 150.0, "", 1.0, "", "t1", ""]],
                    per_wallet=per_wallet,
                )
                self.assertEqual(run_result.returncode, 0, msg=run_result.output)
                want: List[List[str]] = [["1.0", "200.0", "101.0", "99.0"]]
                self.assertEqual(self._get_capital_gains(run_result), want)

    # R19, the example of the review at the switch: 1 unit bought in 2024 at $100 with a stated total of $101 and sold in 2025 at $200. The
    # opening allocation gives the unused lot to Coinbase/Bob with its cost basis of $101, and the sale has a cost basis of $101 and a gain of
    # $99. Before, the opening allocation report showed $101 of unused cost basis but $100 allocated, and the gain was $100.
    def test_stated_total_at_the_opening_allocation(self) -> None:
        run_result = self._run(
            "stated_total_at_the_opening_allocation",
            [["2024-01-10T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 1.0, 100.0, "", 101.0, "", "i1", ""]],
            [["2025-03-01T15:00Z", "Coinbase", "Bob", "", "", "Sell", "B1", 1.0, 200.0, 0.0, "", "", "o1", ""]],
            [],
        )
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        report_path: Path = run_result.get_report_path("opening_allocation")
        # The Summary sheet: unused and allocated units, then unused and allocated cost basis.
        summary_rows: List[List[ReportCell]] = read_sheet_cells(report_path, "Summary") or []
        summary: List[List[str]] = [[cells[column].text for column in (8, 9, 11, 12)] for cells in summary_rows if cells[0].text == "B1"]
        want_summary: List[List[str]] = [["1.0", "1.0", "101.0", "101.0"]]
        self.assertEqual(summary, want_summary)
        # The Allocation sheet: wallet, units, cost basis per unit and cost basis of each allocated piece.
        allocation_rows: List[List[ReportCell]] = read_sheet_cells(report_path, "Allocation") or []
        pieces: List[List[str]] = [[cells[column].text for column in (1, 2, 6, 7, 8)] for cells in allocation_rows if cells[0].text == "B1"]
        want_pieces: List[List[str]] = [["Coinbase", "Bob", "1.0", "101.0", "101.0"]]
        self.assertEqual(pieces, want_pieces)
        want_gains: List[List[str]] = [["1.0", "200.0", "101.0", "99.0"]]
        self.assertEqual(self._get_capital_gains(run_result), want_gains)

    # R19 in what the wallets hold: 0.4 of 1 unit bought in 2025 at $100 with a stated total of $101 are moved to Kraken. The open positions
    # show both wallets with their units at $101 per unit: Coinbase 0.6 units and Kraken 0.4 units, 0.6 and 0.4 of the total cost basis.
    # Before, the units in Kraken cost $100 per unit.
    def test_stated_total_in_the_open_positions(self) -> None:
        run_result = self._run(
            "stated_total_in_the_open_positions",
            [["2025-01-10T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 1.0, 100.0, "", 101.0, "", "i1", ""]],
            [],
            [["2025-02-01T15:00Z", "Coinbase", "Bob", "Kraken", "Bob", "", "B1", 0.4, 150.0, "", 0.4, "", "t1", ""]],
        )
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        want: List[List[str]] = [["Bob", "Coinbase", "0.6", "101.0", "0.6"], ["Bob", "Kraken", "0.4", "101.0", "0.4"]]
        self.assertEqual(self._get_wallet_positions(run_result), want)


if __name__ == "__main__":
    unittest.main()
