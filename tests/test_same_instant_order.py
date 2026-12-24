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

# R13 of the second review of eprbell/rp2#155: the order of the transactions of an instant. Universal application processes in-transactions,
# then out-transactions (e.g. sales), then intra-transactions (transfers). Per-wallet application processes transfers before sales, so that
# coins received at an instant can be sold at that instant. The review decided to keep both orders (changing the universal one would change
# the results of past years), to make the universal one explicit (_universal_processing_order() in input_data.py) and to test it with this
# example from the PR discussion, with FIFO: lot A (1 coin at $100) and lot B (1 coin at $200), then, at the same instant, a sale of 1 coin
# and a transfer from the wallet to itself with a fee of 0.25 coins.

import unittest
from pathlib import Path
from typing import Dict, List, NamedTuple, Tuple, cast

from input_file_common import ROOT_PATH
from linked_exchange_common import AssetRows, buy, sell, write_input
from per_wallet_common import AbstractPerWalletTest, _create_configuration, _In, _Intra, _Out

from rp2.abstract_accounting_method import AbstractAccountingMethod
from rp2.abstract_transaction import AbstractTransaction
from rp2.computed_data import ComputedData
from rp2.configuration import Configuration
from rp2.gain_loss import GainLoss
from rp2.input_data import InputData
from rp2.ods_parser import open_ods, parse_ods
from rp2.plugin.accounting_method.fifo import AccountingMethod as AccountingMethodFIFO
from rp2.plugin.accounting_method.hifo import AccountingMethod as AccountingMethodHIFO
from rp2.plugin.accounting_method.lifo import AccountingMethod as AccountingMethodLIFO
from rp2.plugin.country.us import US
from rp2.rp2_decimal import ZERO, RP2Decimal
from rp2.tax_engine import compute_tax, compute_tax_per_wallet


# The coins (and their cost basis) that a taxable event took from an original lot.
class _Take(NamedTuple):
    taxable_event: str
    lot: str
    crypto_amount: RP2Decimal
    fiat_cost_basis: RP2Decimal


# Takes are compared in the order of their taxable event, then of their lot.
def _take_order(take: _Take) -> Tuple[str, str]:
    return (take.taxable_event, take.lot)


def _takes(computed_data: ComputedData) -> List[_Take]:
    result: List[_Take] = []
    for entry in computed_data.gain_loss_set:
        gain_loss = cast(GainLoss, entry)
        if gain_loss.acquired_lot is not None:
            lot: str = gain_loss.acquired_lot.original_lot.unique_id
            result.append(_Take(gain_loss.taxable_event.unique_id, lot, gain_loss.crypto_amount, gain_loss.fiat_cost_basis))
    return sorted(result, key=_take_order)


def _total_gain(computed_data: ComputedData) -> RP2Decimal:
    return sum((cast(GainLoss, entry).fiat_gain for entry in computed_data.gain_loss_set), ZERO)


# The total gain (or loss) of the long-term and of the short-term disposals.
class _GainByTerm(NamedTuple):
    long_term: RP2Decimal
    short_term: RP2Decimal


def _gain_by_term(computed_data: ComputedData) -> _GainByTerm:
    gain_losses: List[GainLoss] = [cast(GainLoss, entry) for entry in computed_data.gain_loss_set]
    return _GainByTerm(
        sum((gain_loss.fiat_gain for gain_loss in gain_losses if gain_loss.is_long_term_capital_gains()), ZERO),
        sum((gain_loss.fiat_gain for gain_loss in gain_losses if not gain_loss.is_long_term_capital_gains()), ZERO),
    )


class TestSameInstantOrder(AbstractPerWalletTest):
    # The order of universal application: in-transactions, then out-transactions, then intra-transactions, each class in the order of its
    # rows, whatever the order of the rows of different classes. Here the transfer is in the first row and the second sale in the last.
    def test_universal_order(self) -> None:
        configuration = _create_configuration()
        transactions: List[object] = [
            _Intra("T", "2024-03-01T00:00:00+00:00", "Coinbase", "Kraken", "300", "1", "1"),
            _Out("S1", "2024-03-01T00:00:00+00:00", "Coinbase", "300", "0.5"),
            _In("B", "2024-03-01T00:00:00+00:00", "Coinbase", "Buy", "300", "1"),
            _In("A", "2024-01-02T00:00:00+00:00", "Coinbase", "Buy", "100", "2"),
            _Out("S2", "2024-03-01T00:00:00+00:00", "Coinbase", "300", "0.5"),
        ]
        input_data = self._create_input_data(configuration, transactions)
        order: List[str] = [cast(AbstractTransaction, transaction).unique_id for transaction in input_data.create_all_transaction_set(configuration)]
        want: List[str] = ["A", "B", "S1", "S2", "T"]
        self.assertEqual(order, want)

    # The example, before and after the switch. In 2024 both computations use universal application: the sale takes A, then the fee takes
    # 0.25 coins of B. In 2025 per-wallet application pays the fee first, with 0.25 coins of A, and the sale takes the other 0.75 coins of A
    # and 0.25 coins of B. The split between the two events differs (so do the acquisition dates and holding periods each event gets), but
    # the coins, the cost basis ($150) and the gain ($225) in total are the same. The order of the rows of the sale and of the transfer
    # doesn't change the results.
    def test_sale_and_transfer_fee_at_the_same_instant(self) -> None:
        configuration = _create_configuration()
        universal_takes: List[_Take] = [
            _Take("S", "A", RP2Decimal("1"), RP2Decimal("100")),
            _Take("T", "B", RP2Decimal("0.25"), RP2Decimal("50")),
        ]
        per_wallet_takes: List[_Take] = [
            _Take("S", "A", RP2Decimal("0.75"), RP2Decimal("75")),
            _Take("S", "B", RP2Decimal("0.25"), RP2Decimal("50")),
            _Take("T", "A", RP2Decimal("0.25"), RP2Decimal("25")),
        ]
        for year, want_per_wallet in (("2024", universal_takes), ("2025", per_wallet_takes)):
            sale = _Out("S", f"{year}-03-01T00:00:00+00:00", "Coinbase", "300", "1")
            transfer = _Intra("T", f"{year}-03-01T00:00:00+00:00", "Coinbase", "Coinbase", "300", "1", "0.75")
            for rows, last_transactions in (("sale first", [sale, transfer]), ("transfer first", [transfer, sale])):
                with self.subTest(year=year, rows=rows):
                    transactions: List[object] = [
                        _In("A", f"{year}-01-02T00:00:00+00:00", "Coinbase", "Buy", "100", "1"),
                        _In("B", f"{year}-01-03T00:00:00+00:00", "Coinbase", "Buy", "200", "1"),
                        *last_transactions,
                    ]
                    input_data = self._create_input_data(configuration, transactions)
                    universal = compute_tax(configuration, self._create_accounting_engine(None), input_data)
                    per_wallet = compute_tax_per_wallet(configuration, self._create_accounting_engine(None), input_data)
                    self.assertEqual(_takes(universal), universal_takes)
                    self.assertEqual(_takes(per_wallet), want_per_wallet)
                    want_total_gain: RP2Decimal = RP2Decimal("225")
                    self.assertEqual(_total_gain(universal), want_total_gain)
                    self.assertEqual(_total_gain(per_wallet), want_total_gain)

    # The example of the next test in the given year, read from an input file as RP2 reads it: lot "old" (1 coin at $100, two years earlier),
    # then, at the same instant, lot "new" (1 coin at $300, with a crypto fee of 0.1 coins) and a sale of 1 coin at $250.
    def _read_purchase_fee_and_sale(self, year: int) -> Tuple[Configuration, InputData]:
        output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path(f"purchase_fee_and_sale_{year}")
        asset_2_rows: Dict[str, AssetRows] = {
            "B1": AssetRows(
                [buy(f"{year - 2}-03-01T12:00Z", "B1", 1.0, 100.0, "old"), buy(f"{year}-06-01T12:00Z", "B1", 1.0, 300.0, "new", crypto_fee=0.1)],
                [sell(f"{year}-06-01T12:00Z", "B1", 1.0, 250.0, "s1")],
            )
        }
        configuration_path, input_path = write_input(output_dir, asset_2_rows)
        configuration: Configuration = Configuration(str(configuration_path), US())
        input_file_handle: object = open_ods(configuration, str(input_path))
        return configuration, parse_ods(configuration, "B1", input_file_handle)

    # Two out-transactions at the same instant: the sale and the fee of the purchase. The parser models the crypto fee of a purchase with a
    # fee-only out-transaction, which it adds after the rows of the input, with a negative row (its unique id is the purchase's). Both
    # applications process the out-transactions of an instant in the order of the input, so the sale takes its coins first, then the fee:
    # - FIFO: the sale takes "old" (a long-term gain of $150), the fee 0.1 coins of "new" ($30 for $33 of basis, a short-term loss of $3);
    # - LIFO and HIFO: the sale takes "new" (a short-term loss of $80), the fee 0.1 coins of "old" (a long-term gain of $20).
    # The same events give the same results in 2024 (universal application) and in 2025 (per-wallet application). Before the fix per-wallet
    # application processed them by row, so the fee went first and took other coins: e.g. with FIFO, 0.1 coins of "old", and the sale the
    # other 0.9 coins of "old" and 0.1 coins of "new", a long-term gain of $155 and a short-term loss of $8 (the same total).
    def test_purchase_fee_and_sale_at_the_same_instant(self) -> None:
        fifo_takes: List[_Take] = [_Take("new", "new", RP2Decimal("0.1"), RP2Decimal("33")), _Take("s1", "old", RP2Decimal("1"), RP2Decimal("100"))]
        lifo_takes: List[_Take] = [_Take("new", "old", RP2Decimal("0.1"), RP2Decimal("10")), _Take("s1", "new", RP2Decimal("1"), RP2Decimal("330"))]
        cases: List[Tuple[AbstractAccountingMethod, List[_Take], _GainByTerm]] = [
            (AccountingMethodFIFO(), fifo_takes, _GainByTerm(RP2Decimal("150"), RP2Decimal("-3"))),
            (AccountingMethodLIFO(), lifo_takes, _GainByTerm(RP2Decimal("20"), RP2Decimal("-80"))),
            (AccountingMethodHIFO(), lifo_takes, _GainByTerm(RP2Decimal("20"), RP2Decimal("-80"))),
        ]
        for year in (2024, 2025):
            configuration, input_data = self._read_purchase_fee_and_sale(year)
            for method, want_takes, want_gain_by_term in cases:
                with self.subTest(year=year, method=method.name):
                    computed_data = compute_tax_per_wallet(configuration, self._create_accounting_engine({1970: method}), input_data)
                    self.assertEqual(_takes(computed_data), want_takes)
                    self.assertEqual(_gain_by_term(computed_data), want_gain_by_term)


if __name__ == "__main__":
    unittest.main()
