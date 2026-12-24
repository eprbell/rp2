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

# R07 of the second review of eprbell/rp2#155, the general rule of the costs of an exchange whose rows are linked (see linked_exchange.py):
# the country chooses where they go (see ExchangeCostTreatment). In the US, from 2025, they reduce the amount realized of the sale (the asset
# given) and aren't part of the cost basis of the purchase (the asset received). The costs are the fees of the purchase (a cash fee, or a
# crypto fee paid with units held before), a cash fee of the sale and the FEE rows linked to the sale, in any asset: units paid as a fee are
# still a disposal. Before 2025, in other countries and without the links, the results don't change. The example: on 2025-03-01 at 10:00
# UTC, 30 B1 (bought for $10 each) exchanged for 1 B2 worth $300 on Coinbase: without costs, the sale of the B1 has a gain of zero.

import re
import unittest
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple, cast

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

from rp2.abstract_country import ExchangeCostTreatment
from rp2.configuration import Configuration
from rp2.in_transaction import InTransaction
from rp2.input_data import InputData
from rp2.linked_exchange import LinkedExchange, apply_linked_exchanges, resolve_linked_exchanges
from rp2.out_transaction import OutTransaction
from rp2.plugin.country.jp import JP
from rp2.plugin.country.us import US
from rp2.rp2_decimal import RP2Decimal
from rp2.rp2_error import RP2TypeError, RP2ValueError

ROOT_PATH: Path = Path(__file__).parent.parent.absolute()
_TIME: str = "2025-03-01T10:00:00Z"
_B1_PURCHASE: InputRow = buy("2024-06-01T10:00:00Z", "B1", 40.0, 10.0, "p1")
_B2_PURCHASE: InputRow = buy("2024-06-01T10:00:00Z", "B2", 1.0, 200.0, "p2")
_B3_PURCHASE: InputRow = buy("2024-06-01T10:00:00Z", "B3", 10.0, 1.0, "p3")
_FULL_REPORT_SHEETS: List[str] = ["Summary", "B1 In-Out", "B1 Tax", "B2 In-Out", "B2 Tax", "B3 In-Out", "B3 Tax"]
_GENERIC_ENVIRONMENT: Dict[str, str] = {"CURRENCY_CODE": "usd", "LONG_TERM_CAPITAL_GAINS": "365"}
# The fee, the value and the cost basis (value with fee) of the 1 B2 received in the full report, without fees and with a fee of $5.
_B2_WITHOUT_FEES: List[str] = ["0", "300.0", "300.0"]
_B2_WITH_CASH_FEE: List[str] = ["5.0", "300.0", "305.0"]


# The rows of an exchange at the given time: the sale of 30 B1 (with a cash fee, if given), the purchase of 1 B2 (with a crypto fee, if given)
# and a FEE of 2 B3, if fee_in_b3 is True. The rows are linked if linked is True.
def _exchange(timestamp: str, linked: bool, b2_crypto_fee: float = 0.0, sale_cash_fee: float = 0.0, fee_in_b3: bool = False) -> Dict[str, AssetRows]:
    out_asset: str = "B1" if linked else ""
    out_unique_id: str = "s1" if linked else ""
    b3_out_rows: List[InputRow] = [fee(timestamp, "B3", 2.0, 1.0, "f1", out_asset, out_unique_id)] if fee_in_b3 else []
    return {
        "B1": AssetRows([_B1_PURCHASE], [sell(timestamp, "B1", 30.0, 10.0, "s1", fiat_fee=sale_cash_fee or "")]),
        "B2": AssetRows(
            [_B2_PURCHASE, buy(timestamp, "B2", 1.0, 300.0, "b2", crypto_fee=b2_crypto_fee or "", out_asset=out_asset, out_unique_id=out_unique_id)], []
        ),
        "B3": AssetRows([_B3_PURCHASE], b3_out_rows),
    }


# A plugin like the US one whose get_exchange_cost_treatment() returns the name of the treatment instead of an ExchangeCostTreatment.
class _CostTreatmentAsString(US):
    def get_exchange_cost_treatment(self, tax_date: date) -> ExchangeCostTreatment:
        return cast(ExchangeCostTreatment, "disposition")


class TestLinkedExchangeCosts(unittest.TestCase):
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

    # The row of a transaction (by type and unique id) in the In-Out sheet of an asset in the full report.
    def _get_full_report_row(self, run_result: RP2Run, asset: str, transaction_type: str, unique_id: str) -> List[str]:
        rows: List[List[str]] = get_full_report_rows(run_result, asset, transaction_type, unique_id)
        self.assertEqual(len(rows), 1, msg=str(rows))
        return rows[0]

    # The US chooses the treatment by the tax date of the exchange: from January 1st, 2025. Other countries keep the treatment that RP2 has
    # without the links.
    def test_country_choice(self) -> None:
        self.assertEqual(US().get_exchange_cost_treatment(date(2024, 12, 31)), ExchangeCostTreatment.ACQUISITION)
        self.assertEqual(US().get_exchange_cost_treatment(date(2025, 1, 1)), ExchangeCostTreatment.DISPOSITION)
        self.assertEqual(JP().get_exchange_cost_treatment(date(2025, 1, 1)), ExchangeCostTreatment.ACQUISITION)

    # The costs of an exchange reduce the taxable amount of its sale (a SELL), down to zero at most.
    def test_sale_with_exchange_costs(self) -> None:
        configuration: Configuration = Configuration("./config/test_data.ini", US())

        def out(transaction_type: str, fiat_exchange_costs: Optional[RP2Decimal]) -> OutTransaction:
            is_fee: bool = transaction_type == "Fee"
            return OutTransaction(
                configuration,
                _TIME,
                "B1",
                "Coinbase",
                "Bob",
                transaction_type,
                RP2Decimal("10"),
                RP2Decimal("0") if is_fee else RP2Decimal("30"),
                RP2Decimal("2") if is_fee else RP2Decimal("0"),
                row=7,
                fiat_exchange_costs=fiat_exchange_costs,
            )

        sale: OutTransaction = out("Sell", RP2Decimal("5"))
        self.assertEqual(sale.fiat_exchange_costs, RP2Decimal("5"))
        self.assertEqual(sale.fiat_out_no_fee, RP2Decimal("300"))
        self.assertEqual(sale.fiat_taxable_amount, RP2Decimal("295"))
        self.assertIn("fiat_exchange_costs=5.0000", str(sale))
        self.assertEqual(out("Sell", RP2Decimal("300")).fiat_taxable_amount, RP2Decimal("0"))
        self.assertEqual(out("Sell", None).fiat_taxable_amount, RP2Decimal("300"))
        self.assertNotIn("fiat_exchange_costs", str(out("Sell", None)))
        for transaction_type, costs, message in [
            ("Fee", RP2Decimal("5"), "only a SELL out-transaction can have the costs of an exchange, not a FEE"),
            ("Sell", RP2Decimal("300.01"), "the costs of the exchange (300.01) are more than the value of the sale (300)"),
            ("Sell", RP2Decimal("-1"), "Parameter 'fiat_exchange_costs' has non-positive value -1"),
        ]:
            with self.subTest(message=message):
                with self.assertRaisesRegex(RP2ValueError, re.escape(message)):
                    out(transaction_type, costs)
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'fiat_exchange_costs' has non-RP2Decimal value 5"):
            out("Sell", 5)  # type: ignore

    # A cash fee of the purchase in a linked exchange reduces the amount realized of the sale ($295 instead of $300) and isn't part of the
    # cost basis of the B2 received ($300 instead of $305). An ordinary cash purchase keeps its fee in the cost basis ($305). The B2 lots are
    # sold on 2025-06-01, to show their cost basis.
    def test_cash_fee_of_the_purchase(self) -> None:
        rows: Dict[str, AssetRows] = {
            "B1": AssetRows([_B1_PURCHASE], [sell(_TIME, "B1", 30.0, 10.0, "s1")]),
            "B2": AssetRows(
                [
                    _B2_PURCHASE,
                    buy(_TIME, "B2", 1.0, 300.0, "b2", fiat_fee=5.0, out_asset="B1", out_unique_id="s1"),
                    buy("2025-04-01T10:00:00Z", "B2", 1.0, 300.0, "b3", fiat_fee=5.0),
                ],
                [sell("2025-06-01T10:00:00Z", "B2", 3.0, 400.0, "s2")],
            ),
        }
        run_result: RP2Run = self._run("cash_fee_of_the_purchase", rows)
        want_disposals: Dict[str, List[List[str]]] = {
            "Capital Gains": [
                ["30.0", "B1", "06/01/2024", "03/01/2025", "295.0", "300.0", "-5.0"],
                ["1.0", "B2", "06/01/2024", "06/01/2025", "400.0", "200.0", "200.0"],
                ["1.0", "B2", "03/01/2025", "06/01/2025", "400.0", "300.0", "100.0"],
                ["1.0", "B2", "04/01/2025", "06/01/2025", "400.0", "305.0", "95.0"],
            ],
            "Investment Expenses": [],
        }
        self.assertEqual(get_disposals(run_result), want_disposals)
        purchase_row: List[str] = self._get_full_report_row(run_result, "B2", "BUY", "b2")
        self.assertEqual(purchase_row[9:12], _B2_WITHOUT_FEES)
        self.assertIn(
            "Its fees (5 USD) are costs of its exchange with row 7 of the B1 sheet (unique id s1): they reduce the amount realized of that sale",
            purchase_row[15],
        )
        self.assertEqual(self._get_full_report_row(run_result, "B2", "BUY", "b3")[9:12], _B2_WITH_CASH_FEE)
        sale_row: List[str] = self._get_full_report_row(run_result, "B1", "SELL", "s1")
        self.assertEqual(
            sale_row[15],
            "The costs of its exchange with row 4 of the B2 sheet (unique id b2) reduce its amount realized by 5 USD: 5 USD of fees of the purchase",
        )

    # A cash fee of the sale in a linked exchange (crypto_fee 0 and fiat_fee 5) reduces its amount realized.
    def test_cash_fee_of_the_sale(self) -> None:
        run_result: RP2Run = self._run("cash_fee_of_the_sale", _exchange(_TIME, linked=True, sale_cash_fee=5.0))
        want_sales: List[List[str]] = [["30.0", "B1", "06/01/2024", "03/01/2025", "295.0", "300.0", "-5.0"]]
        self.assertEqual(get_disposals(run_result)["Capital Gains"], want_sales)
        self.assertIn("reduce its amount realized by 5 USD: 5 USD of cash fee of this sale", self._get_full_report_row(run_result, "B1", "SELL", "s1")[15])
        self.assertEqual(self._get_full_report_row(run_result, "B2", "BUY", "b2")[9:12], _B2_WITHOUT_FEES)

    # A crypto fee of the purchase paid with B2 held before: the 0.1 B2 are a disposal of the oldest B2 (FIFO), with a gain of $10, and their
    # value ($30) reduces the amount realized of the sale, not the cost basis of the B2 received.
    def test_fee_from_older_holdings(self) -> None:
        run_result: RP2Run = self._run("fee_from_older_holdings", _exchange(_TIME, linked=True, b2_crypto_fee=0.1))
        want_disposals: Dict[str, List[List[str]]] = {
            "Capital Gains": [["30.0", "B1", "06/01/2024", "03/01/2025", "270.0", "300.0", "-30.0"]],
            "Investment Expenses": [["0.1", "B2", "06/01/2024", "03/01/2025", "30.0", "20.0", "10.0"]],
        }
        self.assertEqual(get_disposals(run_result), want_disposals)
        self.assertEqual(self._get_full_report_row(run_result, "B2", "BUY", "b2")[9:12], _B2_WITHOUT_FEES)

    # A fee in a third asset linked to the sale: the 2 B3 are a disposal, and their value ($2) reduces the amount realized of the sale.
    def test_fee_in_a_third_asset(self) -> None:
        run_result: RP2Run = self._run("fee_in_a_third_asset", _exchange(_TIME, linked=True, fee_in_b3=True))
        want_disposals: Dict[str, List[List[str]]] = {
            "Capital Gains": [["30.0", "B1", "06/01/2024", "03/01/2025", "298.0", "300.0", "-2.0"]],
            "Investment Expenses": [["2.0", "B3", "06/01/2024", "03/01/2025", "2.0", "2.0", "0"]],
        }
        self.assertEqual(get_disposals(run_result), want_disposals)
        fee_row: List[str] = self._get_full_report_row(run_result, "B3", "FEE", "f1")
        self.assertIn(
            "Its value (2 USD) is a cost of the exchange of row 7 of the B1 sheet (unique id s1) with row 4 of the B2 sheet (unique id b2)", fee_row[15]
        )
        self.assertIn("2 USD of 2 B3 paid as a fee in row 7 of the B3 sheet (unique id f1)", self._get_full_report_row(run_result, "B1", "SELL", "s1")[15])

    # Without the US rule, the links don't change the results: before 2025 (also an exchange on 2025-01-01 at 03:00 UTC, which is still
    # 2024 in the tax time zone of New York), and in a country that keeps the treatment of RP2 without the links (the generic one). The
    # exchange has a cash fee of the sale, a crypto fee of the purchase paid with B2 held before, and a fee in B3.
    def test_links_without_the_rule(self) -> None:
        for name, timestamp, country_section, sale_date in [
            ("before_2025", "2024-09-01T10:00:00Z", US_COUNTRY_SECTION, "09/01/2024"),
            ("new_york_2024", "2025-01-01T03:00:00Z", "\n[country.us]\ntimezone = America/New_York\n", "12/31/2024"),
        ]:
            with self.subTest(name=name):
                disposals: List[Dict[str, List[List[str]]]] = [
                    get_disposals(self._run(f"{name}_{linked}", _exchange(timestamp, linked, 0.1, 5.0, True), country_section=country_section))
                    for linked in (True, False)
                ]
                self.assertEqual(disposals[0], disposals[1])
                want_sales: List[List[str]] = [["30.0", "B1", "06/01/2024", sale_date, "300.0", "300.0", "0"]]
                self.assertEqual(disposals[0]["Capital Gains"], want_sales)
        reports: List[List[List[str]]] = []
        for linked in (True, False):
            run_result: RP2Run = self._run(
                f"generic_{linked}", _exchange(_TIME, linked, 0.1, 5.0, True), ("rp2_generic", "-m", "fifo"), "", _GENERIC_ENVIRONMENT
            )
            path: Path = run_result.get_report_path("rp2_full_report")
            reports.append([row for sheet in _FULL_REPORT_SHEETS for row in read_sheet_rows(path, sheet) or []])
        self.assertEqual(reports[0], reports[1])

    # The costs of an exchange can't be more than the value of its sale: RP2 stops with an error that names the rows.
    def test_costs_above_the_value_of_the_sale(self) -> None:
        rows: Dict[str, AssetRows] = {
            **_exchange(_TIME, linked=True),
            "B2": AssetRows([_B2_PURCHASE, buy(_TIME, "B2", 1.0, 300.0, "b2", fiat_fee=301.0, out_asset="B1", out_unique_id="s1")], []),
        }
        run_result: RP2Run = run_rp2_on(ROOT_PATH / Path("output") / Path(self.__module__) / Path("costs_above_the_value"), rows)
        self.assertNotEqual(run_result.returncode, 0)
        self.assertIn(
            "The costs of the exchange of row 7 of the B1 sheet (unique id s1) with row 4 of the B2 sheet (unique id b2) (301 USD of fees of the "
            "purchase) are more than the value of the sale (300 USD): RP2 doesn't support an amount realized below zero",
            run_result.output,
        )

    # The input data with the treatment of the country: the US replaces the rows of the exchange (sale, purchase and fees) and keeps the other
    # rows. The input data stays as it is with a country plugin that keeps the treatment of RP2 without the links, and with an exchange
    # without costs.
    def test_apply_linked_exchanges(self) -> None:
        asset_2_input_data: Dict[str, InputData] = self._parse("apply", _exchange(_TIME, True, b2_crypto_fee=0.1, fee_in_b3=True), US())
        result: Dict[str, InputData] = apply_linked_exchanges(US(), asset_2_input_data, resolve_linked_exchanges(asset_2_input_data))
        sales: List[OutTransaction] = [sale for sale in result["B1"].unfiltered_out_transaction_set if isinstance(sale, OutTransaction)]
        costs_and_amounts: List[Tuple[RP2Decimal, RP2Decimal]] = [(sale.fiat_exchange_costs, sale.fiat_taxable_amount) for sale in sales]
        want_costs_and_amounts: List[Tuple[RP2Decimal, RP2Decimal]] = [(RP2Decimal("32"), RP2Decimal("268"))]
        self.assertEqual(costs_and_amounts, want_costs_and_amounts)
        purchases: List[InTransaction] = [purchase for purchase in result["B2"].unfiltered_in_transaction_set if isinstance(purchase, InTransaction)]
        cost_bases: List[RP2Decimal] = [purchase.fiat_in_with_fee for purchase in purchases]
        want_cost_bases: List[RP2Decimal] = [RP2Decimal("200"), RP2Decimal("300")]
        self.assertEqual(cost_bases, want_cost_bases)
        self.assertIs(purchases[0], next(iter(asset_2_input_data["B2"].unfiltered_in_transaction_set)))
        for asset in ("B2", "B3"):
            fees: List[OutTransaction] = [fee for fee in result[asset].unfiltered_out_transaction_set if isinstance(fee, OutTransaction)]
            self.assertEqual(len(fees), 1)
            self.assertIn("is a cost of the exchange of row 7 of the B1 sheet (unique id s1)", fees[0].notes)

        country: US = USWithoutExchangeCostRule()
        asset_2_input_data = self._parse("apply_without_rule", _exchange(_TIME, True, b2_crypto_fee=0.1, fee_in_b3=True), country)
        result = apply_linked_exchanges(country, asset_2_input_data, resolve_linked_exchanges(asset_2_input_data))
        for asset, input_data in asset_2_input_data.items():
            self.assertIs(result[asset], input_data)

        asset_2_input_data = self._parse("apply_without_costs", _exchange(_TIME, True), US())
        exchanges: List[LinkedExchange] = resolve_linked_exchanges(asset_2_input_data)
        self.assertEqual(len(exchanges), 1)
        result = apply_linked_exchanges(US(), asset_2_input_data, exchanges)
        for asset, input_data in asset_2_input_data.items():
            self.assertIs(result[asset], input_data)

    # The treatment of the costs depends on the date of the exchange, so it's checked where it's applied (C15 of the third review of
    # eprbell/rp2#155): a plugin that returns it by name stops RP2 with an error that names the method. Without the check, the name isn't
    # DISPOSITION, and the costs stayed in the cost basis of the purchase without a message.
    def test_cost_treatment_of_the_wrong_kind(self) -> None:
        country = _CostTreatmentAsString()
        asset_2_input_data: Dict[str, InputData] = self._parse("cost_treatment_as_string", _exchange(_TIME, True, b2_crypto_fee=0.1, fee_in_b3=True), country)
        error = "Country plugin _CostTreatmentAsString ('us'): get_exchange_cost_treatment() returned 'disposition', which isn't an ExchangeCostTreatment"
        with self.assertRaisesRegex(RP2TypeError, f"^{re.escape(error)}$"):
            apply_linked_exchanges(country, asset_2_input_data, resolve_linked_exchanges(asset_2_input_data))

    # The input data of each asset of rows, as read with the given country.
    def _parse(self, name: str, rows: Dict[str, AssetRows], country: US) -> Dict[str, InputData]:
        return read_input_data(ROOT_PATH / Path("output") / Path(self.__module__) / Path(name), rows, country)


if __name__ == "__main__":
    unittest.main()
