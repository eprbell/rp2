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

# R33 of the second review of eprbell/rp2#155: the units that a sale takes from its wallet. A sale (OUT row) has crypto_out_no_fee and
# crypto_fee, and the input can also state their total, crypto_out_with_fee, which can differ from crypto_out_no_fee + crypto_fee (e.g.
# because of exchange rounding). The gain/loss computation takes crypto_out_with_fee units from the lots, and now the balances take the
# same units. Before, the balances took crypto_out_no_fee + crypto_fee: at the switch to per-wallet application, a difference of 1E-8
# stopped the computation ("Total wallet balance (0.99) doesn't match unused lot amount (0.98999999)"), and a difference of 4E-11 passed
# that check but then failed the allocation (more units in the wallet than in the lots) or left units and basis unallocated (fewer). The
# input warning compared the units with 2 decimals, so it didn't fire for these differences.
# The example: buy 2 coins for $100 each on Coinbase in 2024, then sell 1 coin with a fee of 0.01 coins and a stated total.

import unittest
from decimal import Decimal
from pathlib import Path
from typing import Dict, List

from input_file_common import ROOT_PATH, US_COUNTRY_SECTION, InputRow, RP2Run, run_rp2
from ods_diff import ReportCell, read_sheet_cells
from per_wallet_common import _COINBASE, _KRAKEN, AbstractPerWalletTest, _allocation_config, _create_configuration, _In, _Intra, _Out

from rp2.account import Account
from rp2.computed_data import ComputedData
from rp2.configuration import Configuration
from rp2.out_transaction import OutTransaction
from rp2.plugin.country.us import US
from rp2.rp2_decimal import RP2Decimal
from rp2.tax_engine import compute_tax_per_wallet

# Stated totals of the sale (crypto_out_no_fee + crypto_fee is 1.01), larger and smaller by 1E-8 and by 4E-11.
_STATED_TOTALS: List[str] = ["1.01000001", "1.00999999", "1.01000000004", "1.00999999996"]


# The exact value of a decimal: RP2Decimal compares values rounded to 13 decimals.
def _exact(value: RP2Decimal) -> Decimal:
    return Decimal(value)


# Through the transaction API.
class TestSaleQuantities(AbstractPerWalletTest):
    def _compute(self, configuration: Configuration, transactions: List[object]) -> ComputedData:
        return compute_tax_per_wallet(configuration, self._create_accounting_engine(None), self._create_input_data(configuration, transactions))

    # The sale in 2024, before the switch, and a purchase in 2025, so that the computation reaches the switch: the unused lot has
    # 2 - stated total coins, the wallet holds as many, and the allocation gives them to it with their cost basis.
    def test_sale_before_the_switch(self) -> None:
        configuration = _create_configuration()
        for stated_total in _STATED_TOTALS:
            with self.subTest(stated_total=stated_total):
                computed_data = self._compute(
                    configuration,
                    [
                        _In("i1", "2024-01-01T00:00:00+00:00", "Coinbase", "Buy", "100", "2"),
                        _Out("o1", "2024-03-01T00:00:00+00:00", "Coinbase", "200", "1", "0.01", crypto_out_with_fee=stated_total),
                        _In("i2", "2025-02-01T00:00:00+00:00", "Coinbase", "Buy", "100", "1"),
                    ],
                )
                allocation = computed_data.opening_allocation
                assert allocation is not None
                left: Decimal = Decimal(2) - Decimal(stated_total)
                self.assertEqual(_exact(allocation.get_opening_balance(_COINBASE)), left)
                self.assertEqual(_exact(allocation.unused_crypto), left)
                self.assertEqual(_exact(allocation.allocated_crypto), left)
                self.assertEqual(_exact(allocation.allocated_cost_basis), _exact(allocation.unused_cost_basis))

    # The same with two wallets: Coinbase sends 1.5 coins to Kraken, which sells. At the switch Coinbase holds 0.5 coins and Kraken
    # 1.5 - stated total, and each wallet gets as many coins of the unused lot.
    def test_sale_before_the_switch_with_two_wallets(self) -> None:
        configuration = _create_configuration(_allocation_config((_COINBASE, _KRAKEN)))
        for stated_total in _STATED_TOTALS:
            with self.subTest(stated_total=stated_total):
                computed_data = self._compute(
                    configuration,
                    [
                        _In("i1", "2024-01-01T00:00:00+00:00", "Coinbase", "Buy", "100", "2"),
                        _Intra("t1", "2024-02-01T00:00:00+00:00", "Coinbase", "Kraken", "100", "1.5", "1.5"),
                        _Out("o1", "2024-03-01T00:00:00+00:00", "Kraken", "200", "1", "0.01", crypto_out_with_fee=stated_total),
                        _In("i2", "2025-02-01T00:00:00+00:00", "Coinbase", "Buy", "100", "1"),
                    ],
                )
                allocation = computed_data.opening_allocation
                assert allocation is not None
                account_2_allocated: Dict[Account, Decimal] = {
                    account: sum((_exact(lot.crypto_in) for lot in allocation.get_allocated_lots(account)), Decimal(0)) for account in (_COINBASE, _KRAKEN)
                }
                want_allocated: Dict[Account, Decimal] = {_COINBASE: Decimal("0.5"), _KRAKEN: Decimal("1.5") - Decimal(stated_total)}
                self.assertEqual(account_2_allocated, want_allocated)

    # The sale in 2025, after the switch: the coins that the wallet holds (its lots) add up to its balance, 2 - stated total, without the
    # warning that they don't. Before, the balance was 0.99 and a warning said that the lots didn't add up to it.
    def test_sale_after_the_switch(self) -> None:
        configuration = _create_configuration()
        for stated_total in _STATED_TOTALS:
            with self.subTest(stated_total=stated_total):
                transactions: List[object] = [
                    _In("i1", "2025-01-02T00:00:00+00:00", "Coinbase", "Buy", "100", "2"),
                    _Out("o1", "2025-03-01T00:00:00+00:00", "Coinbase", "200", "1", "0.01", crypto_out_with_fee=stated_total),
                ]
                input_data = self._create_input_data(configuration, transactions)
                with self.assertNoLogs("rp2", level="WARNING"):
                    computed_data = compute_tax_per_wallet(configuration, self._create_accounting_engine(None), input_data)
                left: Decimal = Decimal(2) - Decimal(stated_total)
                held: Decimal = sum((_exact(wallet_lot.amount) for wallet_lot in computed_data.wallet_lots or []), Decimal(0))
                self.assertEqual(held, left)
                balances: List[Decimal] = [_exact(balance.final_balance) for balance in computed_data.balance_set]
                want_balances: List[Decimal] = [left]
                self.assertEqual(balances, want_balances)

    # A sale of 1 coin with a fee of 0.01 coins and the given stated total.
    @staticmethod
    def _sale(configuration: Configuration, stated_total: str) -> OutTransaction:
        return OutTransaction(
            configuration,
            "2024-03-01T00:00:00+00:00",
            "B1",
            "Coinbase",
            "Bob",
            "Sell",
            RP2Decimal("200"),
            RP2Decimal("1"),
            RP2Decimal("0.01"),
            crypto_out_with_fee=RP2Decimal(stated_total),
        )

    # The input warning compares the units with RP2Decimal's precision (13 decimals) and shows them as they are. Before, it compared them
    # with 2 decimals: a difference of 0.00000001 or even 0.004 coins didn't warn.
    def test_warning_compares_units_at_rp2_precision(self) -> None:
        configuration = Configuration("./config/test_data.ini", US())
        for stated_total in ("1.01000001", "1.014"):
            with self.subTest(stated_total=stated_total):
                with self.assertLogs("rp2", level="WARNING") as logs:
                    self._sale(configuration, stated_total)
                self.assertEqual(len(logs.output), 1, msg=str(logs.output))
                self.assertIn(f"crypto_out_with_fee != crypto_out_no_fee + crypto_fee: {stated_total} != 1.01 (crypto_out_with_fee is used)", logs.output[0])
        # Totals equal at RP2Decimal's precision don't warn.
        for stated_total in ("1.01", "1.01000000000004"):
            with self.subTest(stated_total=stated_total), self.assertNoLogs("rp2", level="WARNING"):
                self._sale(configuration, stated_total)


# Through input files and rp2_us.
class TestSaleQuantitiesThroughInput(unittest.TestCase):
    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name

    def _run(self, name: str, in_rows: List[InputRow], out_rows: List[InputRow], per_wallet: bool) -> RP2Run:
        output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path(name)
        return run_rp2(output_dir, in_rows, out_rows, [], per_wallet=per_wallet, country_section=US_COUNTRY_SECTION)

    # The sale in 2024 with a stated total of 1.01000001, and a purchase in 2025: the opening allocation has 0.98999999 coins and $98.999999
    # of cost basis, unused and allocated. Before, rp2_us stopped with "Total wallet balance (0.99) doesn't match unused lot amount
    # (0.98999999) at the switch to per-wallet application".
    def test_sale_before_the_switch(self) -> None:
        run_result = self._run(
            "sale_before_the_switch",
            [
                ["2024-01-01T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 2.0, 100.0, "", "", "", "i1", ""],
                ["2025-02-01T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 1.0, 100.0, "", "", "", "i2", ""],
            ],
            [["2024-03-01T15:00Z", "Coinbase", "Bob", "", "", "Sell", "B1", 1.0, 200.0, 0.01, 1.01000001, "", "o1", ""]],
            per_wallet=True,
        )
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        # The Summary sheet of the opening allocation report: unused and allocated coins, then unused and allocated cost basis.
        rows: List[List[ReportCell]] = read_sheet_cells(run_result.get_report_path("opening_allocation"), "Summary") or []
        summary: List[List[str]] = [[cells[column].text for column in (8, 9, 11, 12)] for cells in rows if cells[0].text == "B1"]
        want_summary: List[List[str]] = [["0.98999999", "0.98999999", "98.999999", "98.999999"]]
        self.assertEqual(summary, want_summary)

    # With universal application (2023, no country section), the Account Balances of the full report take the stated total too: Coinbase
    # sent 1.01000001 coins and holds 0.98999999, as the lots do. Before, it sent 1.01 and held 0.99.
    def test_account_balances(self) -> None:
        run_result = self._run(
            "account_balances",
            [["2023-01-01T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 2.0, 100.0, "", "", "", "i1", ""]],
            [["2023-03-01T15:00Z", "Coinbase", "Bob", "", "", "Sell", "B1", 1.0, 200.0, 0.01, 1.01000001, "", "o1", ""]],
            per_wallet=False,
        )
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        # Exchange, holder, acquired, sent, received and final balance of each account.
        rows: List[List[ReportCell]] = read_sheet_cells(run_result.get_report_path("rp2_full_report"), "B1 Tax") or []
        balances: List[List[str]] = [
            [cells[column].text for column in (0, 1, 3, 4, 5, 6)] for cells in rows if len(cells) > 6 and cells[0].text == "Coinbase" and cells[2].text == "B1"
        ]
        want_balances: List[List[str]] = [["Coinbase", "Bob", "2.0", "1.01000001", "0", "0.98999999"]]
        self.assertEqual(balances, want_balances)


if __name__ == "__main__":
    unittest.main()
