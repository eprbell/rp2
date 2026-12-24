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

# C14 of the third review of eprbell/rp2#155: reports and messages name a transaction by its unique id or, if it has none, by its row in the
# input, and the transactions that RP2 creates by the transaction they come from (see AbstractTransaction.get_name()). Before, a lot that a
# transfer without unique id created in a wallet was "/-1", and the crypto fee of a purchase without unique id had no name.

import re
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple

from input_file_common import ROOT_PATH, RP2Run
from linked_exchange_common import TAX_REPORT_SHEETS, AssetRows, buy, read_input_data, run_rp2_on, sell
from ods_diff import ReportCell, read_sheet_cells, read_sheet_rows

from rp2.abstract_transaction import TransactionNameTexts
from rp2.account import Account
from rp2.configuration import Configuration
from rp2.in_transaction import InTransaction
from rp2.input_data import InputData
from rp2.intra_transaction import IntraTransaction
from rp2.linked_exchange import apply_linked_exchanges, resolve_linked_exchanges
from rp2.out_transaction import OutTransaction
from rp2.plugin.country.us import US
from rp2.rp2_decimal import RP2Decimal

_KRAKEN: Account = Account("Kraken", "Bob")
_BLOCKFI: Account = Account("BlockFi", "Bob")
_TRANSFER_TIMESTAMP: datetime = datetime(2025, 2, 1, 15, tzinfo=timezone.utc)
_SWITCH_TIMESTAMP: datetime = datetime(2025, 1, 1, tzinfo=timezone.utc)


# The Unique Id cells of a row of the Gain / Loss Detail table of the full report: the taxable event's and the acquired lot's, and whether they
# link to a row of the In-Out sheet.
class _DetailIds(NamedTuple):
    taxable_event: str
    taxable_event_link: bool
    acquired_lot: str
    acquired_lot_link: bool


class TestTransactionNames(unittest.TestCase):
    _configuration: Configuration

    @classmethod
    def setUpClass(cls) -> None:
        cls._configuration = Configuration("./config/test_data.ini", US())

    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name

    # A purchase of 2 B1 on Coinbase, in row 3 of the B1 input sheet.
    def _purchase(self, unique_id: Optional[str]) -> InTransaction:
        return InTransaction(
            self._configuration, "2024-03-01T15:00:00+00:00", "B1", "Coinbase", "Bob", "Buy", RP2Decimal("100"), RP2Decimal("2"), row=3, unique_id=unique_id
        )

    # A transfer of 1 B1 from Coinbase to Kraken, in the given row of the B1 input sheet.
    def _transfer(self, unique_id: Optional[str], row: int = 11) -> IntraTransaction:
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
            row=row,
            unique_id=unique_id,
        )

    # The out-transaction that the input parser creates for a crypto fee of 0.1 B1 of purchase: an artificial row, with the unique id of the
    # purchase.
    def _crypto_fee(self, purchase: InTransaction) -> OutTransaction:
        return OutTransaction(
            self._configuration,
            purchase.timestamp.isoformat(),
            "B1",
            "Coinbase",
            "Bob",
            "Fee",
            RP2Decimal("100"),
            RP2Decimal("0"),
            RP2Decimal("0.1"),
            row=self._configuration.get_new_artificial_id(),
            unique_id=purchase.unique_id,
            crypto_fee_of=purchase,
        )

    # The transactions of the input: their unique id or, without one, their row in the sheet of their asset.
    def test_transactions_of_the_input(self) -> None:
        sale_without_id = OutTransaction(
            self._configuration, "2025-03-01T15:00:00+00:00", "B1", "Kraken", "Bob", "Sell", RP2Decimal("200"), RP2Decimal("1"), RP2Decimal("0"), row=7
        )
        names: Dict[str, str] = {
            "purchase i1": self._purchase("i1").get_name(),
            "purchase": self._purchase(None).get_name(),
            "sale": sale_without_id.get_name(),
            "transfer t1": self._transfer("t1").get_name(),
            "transfer": self._transfer(None).get_name(),
        }
        want_names: Dict[str, str] = {
            "purchase i1": "i1",
            "purchase": "row 3 of the B1 input sheet",
            "sale": "row 7 of the B1 input sheet",
            "transfer t1": "t1",
            "transfer": "row 11 of the B1 input sheet",
        }
        self.assertEqual(names, want_names)

    # A lot that a transfer creates in the receiving wallet is named by its unique id (the transfer's, then its own number, e.g. t1/-4) or, if
    # the transfer has no unique id, by its number and the row of the transfer (before: /-4). A lot moved again is named after the transfer
    # that created it, not after the first one.
    def test_lots_created_by_transfers(self) -> None:
        purchase = self._purchase("i1")
        lot = InTransaction.create_derived_lot(purchase, RP2Decimal("1"), _TRANSFER_TIMESTAMP, _KRAKEN, self._transfer("t1"), "")
        lot_without_id = InTransaction.create_derived_lot(purchase, RP2Decimal("1"), _TRANSFER_TIMESTAMP, _KRAKEN, self._transfer(None), "")
        moved_again = InTransaction.create_derived_lot(lot_without_id, RP2Decimal("1"), _TRANSFER_TIMESTAMP, _BLOCKFI, self._transfer(None, 12), "")
        self.assertEqual(lot.get_name(), f"t1/{lot.row}")
        self.assertEqual(lot.get_name(), lot.unique_id)
        self.assertEqual(lot_without_id.unique_id, f"/{lot_without_id.row}")
        self.assertEqual(lot_without_id.get_name(), f"{lot_without_id.row} of the transfer in row 11 of the B1 input sheet")
        self.assertEqual(moved_again.get_name(), f"{moved_again.row} of the transfer in row 12 of the B1 input sheet")
        self.assertIsNone(purchase.origin)

    # A piece of a lot that the switch to per-wallet application allocates to a wallet has the lot as origin (see
    # UnusedBasisAllocator._create_allocated_lot()): it's named by its unique id (e.g. i1/-5) or, if the lot has none, by its number and the
    # row of the lot (before: /-5).
    def test_pieces_allocated_at_the_switch(self) -> None:
        purchase = self._purchase("i1")
        purchase_without_id = self._purchase(None)
        piece = InTransaction.create_derived_lot(purchase, RP2Decimal("2"), _SWITCH_TIMESTAMP, _KRAKEN, purchase, "")
        piece_without_id = InTransaction.create_derived_lot(purchase_without_id, RP2Decimal("2"), _SWITCH_TIMESTAMP, _KRAKEN, purchase_without_id, "")
        self.assertEqual(piece.get_name(), f"i1/{piece.row}")
        self.assertEqual(piece_without_id.get_name(), f"{piece_without_id.row} of the lot in row 3 of the B1 input sheet")

    # The out-transaction that the input parser creates for the crypto fee of a purchase is named by the unique id of the purchase, as in RP2
    # 1.7.2, or, if it has none, after the purchase's row (before: no name).
    def test_crypto_fee_of_a_purchase(self) -> None:
        self.assertEqual(self._crypto_fee(self._purchase("i1")).get_name(), "i1")
        self.assertEqual(self._crypto_fee(self._purchase(None)).get_name(), "crypto fee of row 3 of the B1 input sheet")

    # The input parser links the out-transaction of the crypto fee to its purchase, and the copy that a linked exchange makes of it keeps the
    # link (see linked_exchange.py). Example: a purchase of 1 B2 without unique id, with a crypto fee of 0.1 B2, in row 3 of the B2 input sheet,
    # paid with the sale x7 of 2 B1 in 2025.
    def test_crypto_fee_through_the_input(self) -> None:
        output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path("crypto_fee_through_the_input")
        asset_2_rows: Dict[str, AssetRows] = {
            "B1": AssetRows([buy("2024-01-10T15:00Z", "B1", 2.0, 100.0, "i1")], [sell("2025-03-01T15:00Z", "B1", 2.0, 150.0, "x7")]),
            "B2": AssetRows([buy("2025-03-01T15:00Z", "B2", 1.0, 300.0, "", crypto_fee=0.1, out_asset="B1", out_unique_id="x7")], []),
        }
        asset_2_input_data: Dict[str, InputData] = read_input_data(output_dir, asset_2_rows, US())
        linked: Dict[str, InputData] = apply_linked_exchanges(US(), asset_2_input_data, resolve_linked_exchanges(asset_2_input_data))
        for description, input_data in (("parsed", asset_2_input_data["B2"]), ("after the linked exchange", linked["B2"])):
            with self.subTest(input_data=description):
                fees: List[OutTransaction] = [
                    transaction for transaction in input_data.unfiltered_out_transaction_set if isinstance(transaction, OutTransaction) and transaction.row < 0
                ]
                self.assertEqual(len(fees), 1)
                crypto_fee_of: Optional[InTransaction] = fees[0].crypto_fee_of
                if crypto_fee_of is None:
                    self.fail("The crypto fee has no purchase")
                self.assertEqual(crypto_fee_of.row, 3)
                self.assertEqual(fees[0].get_name(), "crypto fee of row 3 of the B2 input sheet")

    # Reports name transactions with the texts of their language: every part of a name uses the given texts, also the name of the origin.
    def test_texts_of_the_reports(self) -> None:
        texts = TransactionNameTexts(input_row="R{}@{}", crypto_fee="F[{}]", lot_of_transfer="T[{}<{}]", lot_of_lot="L[{}<{}]")
        purchase = self._purchase(None)
        lot = InTransaction.create_derived_lot(purchase, RP2Decimal("1"), _TRANSFER_TIMESTAMP, _KRAKEN, self._transfer(None), "")
        piece = InTransaction.create_derived_lot(purchase, RP2Decimal("1"), _SWITCH_TIMESTAMP, _KRAKEN, purchase, "")
        names: List[str] = [purchase.get_name(texts), lot.get_name(texts), piece.get_name(texts), self._crypto_fee(purchase).get_name(texts)]
        want_names: List[str] = ["R3@B1", f"T[{lot.row}<R11@B1]", f"L[{piece.row}<R3@B1]", "F[R3@B1]"]
        self.assertEqual(names, want_names)


# C14 of the third review: the Unique Id cells of the reports name the transactions without unique id by their input row, with and without
# -f. Before, they were empty, also where they linked to a row of the In-Out sheet; only a lot that -f leaves out of the In-Out sheet was
# named by its row (R17).
class TestNamesInReports(unittest.TestCase):
    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name

    # The Unique Id cells of the Gain / Loss Detail table (taxable event and acquired lot, columns 10 and 18) and of the US tax report (lot and
    # taxable event, columns 11 and 13), with and without -f. Example: a purchase of 2 B1 without unique id, with a crypto fee of 0.1 B1, in
    # row 3 of the B1 input sheet, and the sale of 1 B1 without unique id, in row 7, in 2024. The crypto fee is a disposal of units of the
    # purchase. With -f between the purchase and the sale, the purchase has no row in the In-Out sheet, so its cells have no link.
    def test_unique_id_cells(self) -> None:
        asset_2_rows: Dict[str, AssetRows] = {
            "B1": AssetRows([buy("2024-01-10T15:00Z", "B1", 2.0, 100.0, "", crypto_fee=0.1)], [sell("2024-03-01T15:00Z", "B1", 1.0, 200.0, "")]),
        }
        purchase, sale, crypto_fee = "row 3 of the B1 input sheet", "row 7 of the B1 input sheet", "crypto fee of row 3 of the B1 input sheet"
        cases: List[Tuple[str, List[str], List[_DetailIds], List[List[str]]]] = [
            (
                "names_in_reports",
                [],
                [_DetailIds(crypto_fee, True, purchase, True), _DetailIds(sale, True, purchase, True)],
                [["Capital Gains", purchase, sale], ["Investment Expenses", purchase, crypto_fee]],
            ),
            (
                "names_in_reports_after_the_start_date",
                ["-f", "2024-02-01"],
                [_DetailIds(sale, True, purchase, False)],
                [["Capital Gains", purchase, sale]],
            ),
        ]
        for name, arguments, want_detail_ids, want_tax_report_ids in cases:
            with self.subTest(arguments=arguments):
                output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path(name)
                run_result: RP2Run = run_rp2_on(output_dir, asset_2_rows, ("rp2_us", "-m", "fifo", *arguments))
                self.assertEqual(run_result.returncode, 0, msg=run_result.output)
                # The rows of gains and losses: their acquired lot description starts with its fraction (e.g. 1/1: ...).
                detail_rows: List[List[ReportCell]] = [
                    cells
                    for cells in read_sheet_cells(run_result.get_report_path("rp2_full_report"), "B1 Tax") or []
                    if len(cells) > 19 and re.match(r"\d+/\d+: ", cells[19].text)
                ]
                detail_ids: List[_DetailIds] = [
                    _DetailIds(cells[10].text, cells[10].link_sheet == "B1 In-Out", cells[18].text, cells[18].link_sheet == "B1 In-Out")
                    for cells in detail_rows
                ]
                self.assertEqual(detail_ids, want_detail_ids)
                tax_report_ids: List[List[str]] = [
                    [sheet, str(row[11]), str(row[13])]
                    for sheet in TAX_REPORT_SHEETS
                    for row in read_sheet_rows(run_result.get_report_path("tax_report_us"), sheet) or []
                    if len(row) > 13 and row[1] == "B1"
                ]
                self.assertEqual(tax_report_ids, want_tax_report_ids)


if __name__ == "__main__":
    unittest.main()
