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

# R07 of the second review of eprbell/rp2#155, withheld units: the withholding field of a linked purchase says that the broker withheld its
# crypto_fee units from the units received, and why (see linked_exchange.py and WithholdingTreatment). In the US, from 2025, withheld units are
# units received, with no gain or loss, and the purchase becomes a lot of the units kept. The value of units withheld as a service fee is a
# cost of the exchange; the value of units withheld for backup withholding is tax withheld, not a cost. Before 2025, and in other countries,
# RP2 warns and keeps the treatment without the withholding: a crypto fee paid with units held before. The example: on 2025-03-01 at 10:00
# UTC, 30 B1 (bought for $10 each) exchanged on Coinbase for 1 B2 worth $300, of which the broker withheld 0.1 B2, worth $30, as a service
# fee. The input has an older B2, bought for $200.

import re
import unittest
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional, Sequence, cast

from input_file_common import RP2Run
from linked_exchange_common import (
    US_COUNTRY_SECTION,
    AssetRows,
    InputRow,
    USWithoutExchangeCostRule,
    buy,
    fee,
    get_disposals,
    get_full_report_rows,
    read_input_data,
    run_rp2_on,
    sell,
)
from ods_diff import read_sheet_rows

from rp2.abstract_country import WithholdingTreatment
from rp2.entry_types import WithholdingPurpose
from rp2.in_transaction import InTransaction
from rp2.input_data import InputData
from rp2.linked_exchange import apply_linked_exchanges, resolve_linked_exchanges
from rp2.plugin.country.jp import JP
from rp2.plugin.country.us import US
from rp2.rp2_decimal import RP2Decimal
from rp2.rp2_error import RP2TypeError

ROOT_PATH: Path = Path(__file__).parent.parent.absolute()
_TIME: str = "2025-03-01T10:00:00Z"
_B1_PURCHASE: InputRow = buy("2024-06-01T10:00:00Z", "B1", 40.0, 10.0, "p1")
_B2_PURCHASE: InputRow = buy("2024-06-01T10:00:00Z", "B2", 1.0, 200.0, "p2")
_B3_PURCHASE: InputRow = buy("2024-06-01T10:00:00Z", "B3", 10.0, 1.0, "p3")
_GENERIC_ENVIRONMENT: Dict[str, str] = {"CURRENCY_CODE": "usd", "LONG_TERM_CAPITAL_GAINS": "365"}
_LOT_NOTE: str = (
    "The broker withheld 0.1 B2 (30 USD) of the 1 B2 received (service_fee): they're units received, which pay a fee of the exchange with row "
    "7 of the B1 sheet (unique id s1), with no gain or loss. This lot has the units kept, and its fee is the value of the withheld units"
)


# The rows of the exchange at the given time: the sale of 30 B1 and the purchase of 1 B2, of which 0.1 B2 withheld with the given purpose. If
# linked is False, the rows aren't linked, and the purchase has a crypto fee of 0.1 B2 without withholding. b2_out_rows are added to the B2
# sheet, and the B3 sheet has a FEE of 2 B3 linked to the sale if fee_in_b3 is True.
def _exchange(
    timestamp: str,
    withholding: str = "service_fee",
    linked: bool = True,
    notes: str = "",
    b2_out_rows: Sequence[InputRow] = (),
    fee_in_b3: bool = False,
) -> Dict[str, AssetRows]:
    out_asset: str = "B1" if linked else ""
    out_unique_id: str = "s1" if linked else ""
    purchase: InputRow = buy(
        timestamp,
        "B2",
        1.0,
        300.0,
        "b2",
        crypto_fee=0.1,
        out_asset=out_asset,
        out_unique_id=out_unique_id,
        withholding=withholding if linked else "",
        notes=notes,
    )
    return {
        "B1": AssetRows([_B1_PURCHASE], [sell(timestamp, "B1", 30.0, 10.0, "s1")]),
        "B2": AssetRows([_B2_PURCHASE, purchase], list(b2_out_rows)),
        "B3": AssetRows([_B3_PURCHASE], [fee(timestamp, "B3", 2.0, 1.0, "f1", "B1", "s1")] if fee_in_b3 else []),
    }


# A plugin like the US one whose get_withholding_treatment() returns the name of the treatment instead of a WithholdingTreatment.
class _WithholdingTreatmentAsString(US):
    def get_withholding_treatment(self, tax_date: date, purpose: WithholdingPurpose) -> WithholdingTreatment:
        return cast(WithholdingTreatment, "withheld_fee")


class TestLinkedExchangeWithholding(unittest.TestCase):
    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name

    def _run(
        self,
        name: str,
        rows: Dict[str, AssetRows],
        command: Sequence[str] = ("rp2_us", "-m", "fifo"),
        country_section: str = US_COUNTRY_SECTION,
        environment: Optional[Dict[str, str]] = None,
    ) -> RP2Run:
        run_result: RP2Run = run_rp2_on(ROOT_PATH / Path("output") / Path(self.__module__) / Path(name), rows, command, country_section, environment)
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        return run_result

    # The US chooses the treatment by the tax date of the exchange and the purpose of the withholding, from January 1st, 2025: units withheld
    # as a service fee pay a fee, and units withheld for backup withholding pay a tax. Other countries keep the treatment without the
    # withholding.
    def test_country_choice(self) -> None:
        self.assertEqual(US().get_withholding_treatment(date(2024, 12, 31), WithholdingPurpose.SERVICE_FEE), WithholdingTreatment.CRYPTO_FEE)
        self.assertEqual(US().get_withholding_treatment(date(2025, 1, 1), WithholdingPurpose.SERVICE_FEE), WithholdingTreatment.WITHHELD_FEE)
        self.assertEqual(US().get_withholding_treatment(date(2024, 12, 31), WithholdingPurpose.BACKUP_WITHHOLDING), WithholdingTreatment.CRYPTO_FEE)
        self.assertEqual(US().get_withholding_treatment(date(2025, 1, 1), WithholdingPurpose.BACKUP_WITHHOLDING), WithholdingTreatment.WITHHELD_TAX)
        for purpose in WithholdingPurpose:
            self.assertEqual(JP().get_withholding_treatment(date(2025, 1, 1), purpose), WithholdingTreatment.CRYPTO_FEE)

    # In the US in 2025, the 0.1 B2 withheld as a service fee are units received: no disposal of the older B2 (which keeps its 1 B2 and its
    # $200), no gain or loss, and their value ($30) is a cost of the exchange, with the 2 B3 paid as a fee: the B1 sold have an amount
    # realized of $268. The purchase becomes a lot of the 0.9 B2 kept, with a cost basis of $270, sold on 2025-06-01 with the older B2 (the
    # units add up: 1.9 B2).
    def test_withheld_service_fee(self) -> None:
        b2_sale: InputRow = sell("2025-06-01T10:00:00Z", "B2", 1.9, 400.0, "s2")
        run_result: RP2Run = self._run("withheld_service_fee", _exchange(_TIME, notes="Coinbase convert", b2_out_rows=[b2_sale], fee_in_b3=True))
        want_disposals: Dict[str, List[List[str]]] = {
            "Capital Gains": [
                ["30.0", "B1", "06/01/2024", "03/01/2025", "268.0", "300.0", "-32.0"],
                ["1.0", "B2", "06/01/2024", "06/01/2025", "400.0", "200.0", "200.0"],
                ["0.9", "B2", "03/01/2025", "06/01/2025", "360.0", "270.0", "90.0"],
            ],
            "Investment Expenses": [["2.0", "B3", "06/01/2024", "03/01/2025", "2.0", "2.0", "0"]],
        }
        self.assertEqual(get_disposals(run_result), want_disposals)
        lots: List[List[str]] = get_full_report_rows(run_result, "B2", "BUY", "b2")
        self.assertEqual(len(lots), 1)
        want_lot_cells: List[str] = ["0.9", "1.9", "0", "270.0", "270.0"]
        self.assertEqual(lots[0][7:12], want_lot_cells)
        self.assertEqual(
            lots[0][15],
            f"Coinbase convert; {_LOT_NOTE}; Its fees (30 USD) are costs of its exchange with row 7 of the B1 sheet (unique id s1): they reduce "
            "the amount realized of that sale and aren't part of the cost basis of this purchase",
        )
        no_rows: List[List[str]] = []
        self.assertEqual(get_full_report_rows(run_result, "B2", "FEE", "b2"), no_rows)
        sales: List[List[str]] = get_full_report_rows(run_result, "B1", "SELL", "s1")
        self.assertIn("reduce its amount realized by 32 USD: 30 USD of fees of the purchase, 2 USD of 2 B3 paid as a fee", sales[0][15])
        self.assertNotIn("WARNING", run_result.output)

    # Units withheld for backup withholding pay a tax, not a cost: in the US in 2025, an exchange whose 0.1 B2 are withheld for backup
    # withholding (on 2025-03-02) has a sale with an amount realized of $300, while one whose 0.1 B2 are withheld as a service fee (on
    # 2025-03-01) has one of $270. Both purchases become lots of 0.9 B2 with a cost basis of $270, the withheld units have no gain or loss,
    # and RP2 logs the tax withheld.
    def test_backup_withholding(self) -> None:
        second_time: str = "2025-03-02T10:00:00Z"
        rows: Dict[str, AssetRows] = {
            "B1": AssetRows(
                [buy("2024-06-01T10:00:00Z", "B1", 60.0, 10.0, "p1")], [sell(_TIME, "B1", 30.0, 10.0, "s1"), sell(second_time, "B1", 30.0, 10.0, "s3")]
            ),
            "B2": AssetRows(
                [
                    _B2_PURCHASE,
                    buy(_TIME, "B2", 1.0, 300.0, "b2", crypto_fee=0.1, out_asset="B1", out_unique_id="s1", withholding="service_fee"),
                    buy(second_time, "B2", 1.0, 300.0, "b4", crypto_fee=0.1, out_asset="B1", out_unique_id="s3", withholding="backup_withholding"),
                ],
                [],
            ),
        }
        run_result: RP2Run = self._run("backup_withholding", rows)
        want_disposals: Dict[str, List[List[str]]] = {
            "Capital Gains": [
                ["30.0", "B1", "06/01/2024", "03/01/2025", "270.0", "300.0", "-30.0"],
                ["30.0", "B1", "06/01/2024", "03/02/2025", "300.0", "300.0", "0"],
            ],
            "Investment Expenses": [],
        }
        self.assertEqual(get_disposals(run_result), want_disposals)
        lots: List[List[str]] = get_full_report_rows(run_result, "B2", "BUY", "b4")
        self.assertEqual(len(lots), 1)
        want_lot_cells: List[str] = ["0.9", "2.8", "0", "270.0", "270.0"]
        self.assertEqual(lots[0][7:12], want_lot_cells)
        self.assertEqual(
            lots[0][15],
            "The broker withheld 0.1 B2 (30 USD) of the 1 B2 received (backup_withholding): they're units received, which pay a tax withheld, with "
            "no gain or loss, and their value isn't a cost of the exchange with row 8 of the B1 sheet (unique id s3). This lot has the units kept",
        )
        no_notes: List[str] = []
        self.assertEqual(get_full_report_rows(run_result, "B1", "SELL", "s3")[0][15:], no_notes)
        self.assertIn(
            "INFO: row 5 of the B2 sheet (unique id b4): the broker withheld 0.1 B2 (30 USD) of the 1 B2 received (backup_withholding), which is "
            "tax withheld, not a cost of the exchange",
            run_result.output,
        )
        self.assertEqual(run_result.output.count("which is tax withheld"), 1)
        self.assertNotIn("WARNING", run_result.output)

    # Without a treatment of withheld units, RP2 warns, naming the row, and keeps the treatment without the withholding: before 2025 in the
    # US, the 0.1 B2 are a fee paid with the oldest B2 (FIFO), with $20 of cost basis and a gain of $10, as with an unlinked crypto fee, for
    # either purpose; the same with the generic country in 2025.
    def test_withholding_without_treatment(self) -> None:
        timestamp: str = "2024-09-01T10:00:00Z"
        for purpose in ("service_fee", "backup_withholding"):
            with self.subTest(purpose=purpose):
                disposals: List[Dict[str, List[List[str]]]] = []
                for linked in (True, False):
                    run_result: RP2Run = self._run(f"us_2024_{purpose}_{linked}", _exchange(timestamp, withholding=purpose, linked=linked))
                    disposals.append(get_disposals(run_result))
                    warning: str = (
                        f"WARNING: row 4 of the B2 sheet (unique id b2) has withholding {purpose}, but RP2 has no treatment of withheld units for "
                        "the country (US) on 2024-09-01: its crypto_fee (0.1 B2) is a fee paid with units held before, with its gain or loss, as "
                        "without the withholding"
                    )
                    self.assertEqual(warning in run_result.output, linked, msg=run_result.output)
                self.assertEqual(disposals[0], disposals[1])
                want_fees: List[List[str]] = [["0.1", "B2", "06/01/2024", "09/01/2024", "30.0", "20.0", "10.0"]]
                self.assertEqual(disposals[0]["Investment Expenses"], want_fees)

        reports: List[List[List[str]]] = []
        for linked in (True, False):
            run_result = self._run(f"generic_{linked}", _exchange(_TIME, linked=linked), ("rp2_generic", "-m", "fifo"), "", _GENERIC_ENVIRONMENT)
            path: Path = run_result.get_report_path("rp2_full_report")
            reports.append([row for sheet in ("B1 Tax", "B2 In-Out", "B2 Tax") for row in read_sheet_rows(path, sheet) or []])
            self.assertEqual("no treatment of withheld units for the country (GENERIC) on 2025-03-01" in run_result.output, linked)
        self.assertEqual(reports[0], reports[1])

    # The treatment of withheld units doesn't depend on the treatment of the costs: with a country like the US that keeps the costs in the cost
    # basis of the purchase, the lot of the 0.9 B2 kept has a cost basis of $300 (its $270 and the $30 of the withheld units), and the sale
    # doesn't change. The parser's note about the fee-only out-transaction, which is removed, is removed too.
    def test_withheld_fee_in_the_cost_basis(self) -> None:
        country: US = USWithoutExchangeCostRule()
        asset_2_input_data: Dict[str, InputData] = read_input_data(
            ROOT_PATH / Path("output") / Path(self.__module__) / Path("cost_basis"), _exchange(_TIME), country
        )
        result: Dict[str, InputData] = apply_linked_exchanges(country, asset_2_input_data, resolve_linked_exchanges(asset_2_input_data))
        self.assertIs(result["B1"], asset_2_input_data["B1"])
        lots: List[InTransaction] = [lot for lot in result["B2"].unfiltered_in_transaction_set if isinstance(lot, InTransaction)]
        self.assertIs(lots[0], next(iter(asset_2_input_data["B2"].unfiltered_in_transaction_set)))
        lot: List[RP2Decimal] = [lots[1].crypto_in, lots[1].fiat_in_no_fee, lots[1].fiat_fee, lots[1].fiat_in_with_fee]
        want_lot: List[RP2Decimal] = [RP2Decimal("0.9"), RP2Decimal("270"), RP2Decimal("30"), RP2Decimal("300")]
        self.assertEqual(lot, want_lot)
        self.assertEqual(lots[1].notes, _LOT_NOTE)
        self.assertTrue(result["B2"].unfiltered_out_transaction_set.is_empty())

    # The treatment of withheld units depends on the date of the exchange and on the purpose, so it's checked where it's applied (C15 of the
    # third review of eprbell/rp2#155): a plugin that returns it by name stops RP2 with an error that names the method.
    def test_withholding_treatment_of_the_wrong_kind(self) -> None:
        country = _WithholdingTreatmentAsString()
        asset_2_input_data: Dict[str, InputData] = read_input_data(
            ROOT_PATH / Path("output") / Path(self.__module__) / Path("treatment_as_string"), _exchange(_TIME), country
        )
        error = "Country plugin _WithholdingTreatmentAsString ('us'): get_withholding_treatment() returned 'withheld_fee', which isn't a WithholdingTreatment"
        with self.assertRaisesRegex(RP2TypeError, f"^{re.escape(error)}$"):
            apply_linked_exchanges(country, asset_2_input_data, resolve_linked_exchanges(asset_2_input_data))


if __name__ == "__main__":
    unittest.main()
