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

# R07 of the second review of eprbell/rp2#155: the input can link the two sides of a crypto-to-crypto exchange (see linked_exchange.py). The
# purchase of the asset received links to the sale of the asset given with exchange_out_asset and exchange_out_unique_id, fees paid to effect
# the exchange link to it the same way, and the withholding of the purchase says that the broker withheld its crypto_fee units from the units
# received. These tests check the columns, the rows and the links between the sheets; the tax effects are tested in the other test_linked_*
# files. The example: on 2025-03-01 at 10:00 UTC, 30 B1 exchanged for 1 B2 on Coinbase (the sale has unique id s1).

import re
import unittest
from configparser import ConfigParser
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Dict, List, Optional

from linked_exchange_common import HEADER_SECTIONS, AssetRows, InputRow, buy, fee, run_rp2_on, sell, write_input

from rp2.configuration import Configuration
from rp2.entry_types import ExchangeLink, WithholdingPurpose
from rp2.in_transaction import InTransaction
from rp2.input_data import InputData
from rp2.linked_exchange import LinkedExchange, resolve_linked_exchanges
from rp2.ods_parser import open_ods, parse_ods
from rp2.out_transaction import OutTransaction
from rp2.plugin.country.us import US
from rp2.rp2_decimal import RP2Decimal
from rp2.rp2_error import RP2TypeError, RP2ValueError
from rp2.transaction_set import TransactionSet

ROOT_PATH: Path = Path(__file__).parent.parent.absolute()
_TIME: str = "2025-03-01T10:00:00Z"
_B1_PURCHASE: InputRow = buy("2024-06-01T10:00:00Z", "B1", 40.0, 10.0, "p1")
_B2_PURCHASE: InputRow = buy("2024-06-01T10:00:00Z", "B2", 1.0, 200.0, "p2")
_B3_PURCHASE: InputRow = buy("2024-06-01T10:00:00Z", "B3", 10.0, 1.0, "p3")


class TestLinkedExchangeInput(unittest.TestCase):
    _configuration: Configuration

    @classmethod
    def setUpClass(cls) -> None:
        cls._configuration = Configuration("./config/test_data.ini", US())

    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name

    # An IN transaction of 1 B2 at $300 bought on Coinbase by Bob at _TIME, with the given fields.
    def _purchase(
        self,
        exchange_out_asset: Optional[str] = "B1",
        exchange_out_unique_id: Optional[str] = "s1",
        withholding: Optional[str] = None,
        crypto_fee: Optional[str] = None,
        transaction_type: str = "Buy",
        asset: str = "B2",
        timestamp: str = _TIME,
        exchange: str = "Coinbase",
        row: int = 5,
    ) -> InTransaction:
        return InTransaction(
            self._configuration,
            timestamp,
            asset,
            exchange,
            "Bob",
            transaction_type,
            RP2Decimal("300"),
            RP2Decimal("1"),
            crypto_fee=RP2Decimal(crypto_fee) if crypto_fee else None,
            row=row,
            unique_id="b2",
            exchange_out_asset=exchange_out_asset,
            exchange_out_unique_id=exchange_out_unique_id,
            withholding=withholding,
        )

    # An OUT transaction of the given type and asset at _TIME, with the given fields.
    def _out(
        self,
        transaction_type: str = "Sell",
        asset: str = "B1",
        unique_id: str = "s1",
        exchange_out_asset: Optional[str] = None,
        exchange_out_unique_id: Optional[str] = None,
        row: int = 7,
        holder: str = "Bob",
    ) -> OutTransaction:
        is_fee: bool = transaction_type == "Fee"
        return OutTransaction(
            self._configuration,
            _TIME,
            asset,
            "Coinbase",
            holder,
            transaction_type,
            RP2Decimal("10"),
            RP2Decimal("0") if is_fee else RP2Decimal("30"),
            RP2Decimal("2") if is_fee else RP2Decimal("0"),
            row=row,
            unique_id=unique_id,
            exchange_out_asset=exchange_out_asset,
            exchange_out_unique_id=exchange_out_unique_id,
        )

    # The input data of an asset with the given IN and OUT transactions (an IN transaction is added if there's none).
    def _input_data(self, asset: str, in_transactions: List[InTransaction], out_transactions: List[OutTransaction]) -> InputData:
        in_set: TransactionSet = TransactionSet(self._configuration, "IN", asset)
        for in_transaction in in_transactions or [self._purchase(None, None, asset=asset, timestamp="2024-06-01T10:00:00Z", row=3)]:
            in_set.add_entry(in_transaction)
        out_set: TransactionSet = TransactionSet(self._configuration, "OUT", asset)
        for out_transaction in out_transactions:
            out_set.add_entry(out_transaction)
        return InputData(asset, in_set, out_set, TransactionSet(self._configuration, "INTRA", asset))

    def _assert_value_error(self, message: str, rows: Dict[str, InputData]) -> None:
        with self.assertRaisesRegex(RP2ValueError, re.escape(message)):
            resolve_linked_exchanges(rows)

    # The columns go together: the asset and the unique id of the sale, and the withholding needs them. withholding is only an IN column.
    def test_configuration_columns(self) -> None:
        def check(old: str, new: str, message: Optional[str]) -> None:
            with TemporaryDirectory() as directory:
                path: Path = Path(directory) / Path("config.ini")
                path.write_text("[general]\nassets = B1\nexchanges = Coinbase\nholders = Bob\n" + HEADER_SECTIONS.replace(old, new), encoding="utf-8")
                if message is None:
                    self.assertTrue(Configuration(str(path), US()).has_exchange_links)
                    return
                with self.assertRaisesRegex(RP2ValueError, re.escape(message)):
                    Configuration(str(path), US())

        check("", "", None)
        check("exchange_out_unique_id = 16\nwithholding = 17\n", "withholding = 17\n", "section 'in_header' must have both 'exchange_out_asset' and")
        check("notes = 13\nexchange_out_asset = 15\nexchange_out_unique_id = 16\n\n", "notes = 13\nexchange_out_asset = 15\n\n", "section 'out_header'")
        check("exchange_out_asset = 15\nexchange_out_unique_id = 16\nwithholding = 17\n", "withholding = 17\n", "has 'withholding' without")
        check("notes = 13\nexchange_out_asset = 15\nexchange_out_unique_id = 16\n\n", "notes = 13\nwithholding = 17\n\n", "invalid column header")
        config: ConfigParser = ConfigParser()
        config.read("./config/test_data.ini")
        self.assertFalse(Configuration("./config/test_data.ini", US()).has_exchange_links)

    # The fields of a row: the link (both fields, a known asset other than the row's) on a BUY or a FEE, and a valid withholding on a BUY
    # with the link and withheld units fewer than the units received. A blank withholding is no withholding.
    def test_row_fields(self) -> None:
        purchase: InTransaction = self._purchase(withholding="Service_Fee ", crypto_fee="0.1")
        self.assertEqual(purchase.exchange_link, ExchangeLink("B1", "s1"))
        self.assertEqual(purchase.withholding, WithholdingPurpose.SERVICE_FEE)
        self.assertEqual(str(purchase.exchange_link), "B1/s1")
        self.assertIsNone(self._purchase(withholding="  ", crypto_fee="0.1").withholding)
        self.assertIsNone(self._purchase(None, None).exchange_link)
        self.assertIsNone(self._purchase("", " ").exchange_link)
        linked_fee: OutTransaction = self._out("Fee", "B3", "f1", "B1", "s1")
        self.assertEqual(linked_fee.exchange_link, ExchangeLink("B1", "s1"))
        self.assertIsNone(self._out().exchange_link)
        for fields, message in [
            ({"exchange_out_unique_id": None}, "'exchange_out_asset' and 'exchange_out_unique_id' go together"),
            ({"exchange_out_asset": None}, "'exchange_out_asset' and 'exchange_out_unique_id' go together"),
            ({"exchange_out_asset": "B9"}, "Parameter 'exchange_out_asset' value is not known: B9"),
            ({"exchange_out_asset": "B2"}, "an exchange gives one asset for another, so 'exchange_out_asset' can't be B2"),
            ({"transaction_type": "Interest"}, "only a BUY in-transaction can be the purchase side of an exchange"),
            ({"withholding": "fee", "crypto_fee": "0.1"}, "invalid 'withholding' value 'fee': use service_fee or backup_withholding"),
            ({"withholding": "service_fee", "exchange_out_asset": None, "exchange_out_unique_id": None}, "'withholding' needs the link"),
            ({"withholding": "backup_withholding"}, "'withholding' says that the broker withheld the crypto_fee units"),
            ({"withholding": "service_fee", "crypto_fee": "1"}, "must be fewer than the units received (crypto_in 1)"),
        ]:
            with self.subTest(fields=fields):
                with self.assertRaisesRegex(RP2ValueError, re.escape(message)):
                    self._purchase(**fields)  # type: ignore
        with self.assertRaisesRegex(RP2ValueError, re.escape("only a FEE out-transaction can be linked to the sale of an exchange")):
            self._out("Sell", "B3", "x", "B1", "s1")
        with self.assertRaisesRegex(RP2TypeError, "Field value is not a string or a number"):
            self._purchase(exchange_out_unique_id=["s1"])  # type: ignore

    # A link finds exactly one SELL with the same timestamp, exchange and holder, a sale has one purchase at most, and fees link to sales
    # that a purchase links to. The fees include the crypto fee of the purchase (a fee-only out-transaction linked to the sale).
    def test_links(self) -> None:
        sale: OutTransaction = self._out()
        purchase: InTransaction = self._purchase()
        third_asset_fee: OutTransaction = self._out("Fee", "B3", "f1", "B1", "s1")
        exchanges: List[LinkedExchange] = resolve_linked_exchanges(
            {"B1": self._input_data("B1", [], [sale]), "B2": self._input_data("B2", [purchase], []), "B3": self._input_data("B3", [], [third_asset_fee])}
        )
        want_exchanges: List[LinkedExchange] = [LinkedExchange(sale, purchase, (third_asset_fee,))]
        self.assertEqual(exchanges, want_exchanges)
        no_exchanges: List[LinkedExchange] = []
        self.assertEqual(resolve_linked_exchanges({"B1": self._input_data("B1", [], [sale])}), no_exchanges)

        self._assert_value_error(
            "row 5 of the B2 sheet (unique id b2) is linked to the sale B1/s1, but the B1 sheet wasn't read", {"B2": self._input_data("B2", [purchase], [])}
        )
        for b1_rows, message in [
            ([], "the B1 sheet has no OUT row of type SELL with unique id s1"),
            ([self._out("Gift")], "the B1 sheet has no OUT row of type SELL with unique id s1: row 7 of the B1 sheet (unique id s1) has it, but isn't a SELL"),
            ([sale, self._out(row=9)], "more than one OUT row of type SELL of the B1 sheet has unique id s1 (row 7 of the B1 sheet (unique id s1), row 9"),
            ([self._out(holder="Alice")], "(2025-03-01 10:00:00+00:00, Coinbase/Bob) is linked to row 7 of the B1 sheet (unique id s1) (2025-03-01"),
        ]:
            with self.subTest(message=message):
                self._assert_value_error(message, {"B1": self._input_data("B1", [], b1_rows), "B2": self._input_data("B2", [purchase], [])})
        for other_purchase, message in [
            (self._purchase(timestamp="2025-03-01T10:00:01Z"), "the rows of an exchange must have the same timestamp, exchange and holder"),
            (self._purchase(exchange="Kraken"), "the rows of an exchange must have the same timestamp, exchange and holder"),
        ]:
            with self.subTest(message=message):
                self._assert_value_error(message, {"B1": self._input_data("B1", [], [sale]), "B2": self._input_data("B2", [other_purchase], [])})
        self._assert_value_error(
            "row 5 of the B2 sheet (unique id b2) and row 6 of the B3 sheet (unique id b2) are both linked to row 7 of the B1 sheet (unique id s1)",
            {
                "B1": self._input_data("B1", [], [sale]),
                "B2": self._input_data("B2", [purchase], []),
                "B3": self._input_data("B3", [self._purchase(asset="B3", row=6)], []),
            },
        )
        self._assert_value_error(
            "row 7 of the B3 sheet (unique id f1) is linked to row 7 of the B1 sheet (unique id s1), which no purchase is linked to",
            {"B1": self._input_data("B1", [], [sale]), "B3": self._input_data("B3", [], [third_asset_fee])},
        )

    # The input parser splits a purchase with a crypto fee into the purchase and a fee-only out-transaction: the purchase keeps the link, and
    # the fee gets the link and the withholding.
    def test_parsed_purchase_with_withheld_units(self) -> None:
        output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path("parsed")
        rows: Dict[str, AssetRows] = {
            "B1": AssetRows([_B1_PURCHASE], [sell(_TIME, "B1", 30.0, 10.0, "s1")]),
            "B2": AssetRows([buy(_TIME, "B2", 1.0, 300.0, "b2", crypto_fee=0.1, out_asset="B1", out_unique_id="s1", withholding="service_fee")], []),
        }
        configuration_path, input_path = write_input(output_dir, rows)
        configuration: Configuration = Configuration(str(configuration_path), US())
        input_file_handle: object = open_ods(configuration, str(input_path))
        asset_2_input_data: Dict[str, InputData] = {asset: parse_ods(configuration, asset, input_file_handle) for asset in ("B1", "B2")}
        exchanges: List[LinkedExchange] = resolve_linked_exchanges(asset_2_input_data)
        self.assertEqual(len(exchanges), 1)
        self.assertEqual((exchanges[0].sale.asset, exchanges[0].sale.unique_id), ("B1", "s1"))
        self.assertEqual(exchanges[0].purchase.exchange_link, ExchangeLink("B1", "s1"))
        self.assertIsNone(exchanges[0].purchase.withholding)
        self.assertEqual(exchanges[0].purchase.crypto_fee, RP2Decimal("0"))
        self.assertEqual(len(exchanges[0].fees), 1)
        self.assertEqual(exchanges[0].fees[0].withholding, WithholdingPurpose.SERVICE_FEE)
        self.assertEqual(exchanges[0].fees[0].crypto_fee, RP2Decimal("0.1"))
        self.assertLess(exchanges[0].fees[0].row, 0)

    # With -a, RP2 reads the sheets of all the assets, to find the other side of each link: either side can be selected, a link to a missing
    # sale is an error, and so is an error in the sheet of another asset.
    def test_selected_asset(self) -> None:
        rows: Dict[str, AssetRows] = {
            "B1": AssetRows([_B1_PURCHASE], [sell(_TIME, "B1", 30.0, 10.0, "s1")]),
            "B2": AssetRows([_B2_PURCHASE, buy(_TIME, "B2", 1.0, 300.0, "b2", out_asset="B1", out_unique_id="s1")], []),
            "B3": AssetRows([_B3_PURCHASE], [fee(_TIME, "B3", 2.0, 1.0, "f1", "B1", "s1")]),
        }
        for asset in ("B1", "B2", "B3"):
            with self.subTest(asset=asset):
                run_result = run_rp2_on(
                    ROOT_PATH / Path("output") / Path(self.__module__) / Path(f"selected_{asset}"), rows, ["rp2_us", "-m", "fifo", "-a", asset]
                )
                self.assertEqual(run_result.returncode, 0, msg=run_result.output)
                self.assertIn(f"INFO: Reading the sheets of all the assets to find the linked exchanges of {asset}", run_result.output)
                self.assertIn("INFO: Linked exchanges: 1", run_result.output)
        broken_link: Dict[str, AssetRows] = {
            **rows,
            "B2": AssetRows([_B2_PURCHASE, buy(_TIME, "B2", 1.0, 300.0, "b2", out_asset="B1", out_unique_id="s9")], []),
        }
        run_result = run_rp2_on(ROOT_PATH / Path("output") / Path(self.__module__) / Path("broken_link"), broken_link, ["rp2_us", "-m", "fifo", "-a", "B1"])
        self.assertNotEqual(run_result.returncode, 0)
        self.assertIn("is linked to the sale B1/s9, but the B1 sheet has no OUT row of type SELL with unique id s9", run_result.output)
        broken_sheet: Dict[str, AssetRows] = {**rows, "B3": AssetRows([buy("2024-06-01T10:00:00Z", "B3", 10.0, 1.0, "p3", transaction_type="Move")], [])}
        run_result = run_rp2_on(ROOT_PATH / Path("output") / Path(self.__module__) / Path("broken_sheet"), broken_sheet, ["rp2_us", "-m", "fifo", "-a", "B1"])
        self.assertNotEqual(run_result.returncode, 0)
        self.assertIn("B3", run_result.output)


if __name__ == "__main__":
    unittest.main()
