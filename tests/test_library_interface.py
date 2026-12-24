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

# The Python interface of RP2 for code that uses it as a library (R14 of the third review of eprbell/rp2#155): calls written for RP2 1.7.2
# that must still work, and the replacements that the "Python API" entry of the CHANGELOG gives for the parts that were removed.

import unittest
from datetime import date
from typing import Iterable, List, NamedTuple, cast

from per_wallet_common import _ASSET, AbstractPerWalletTest, _create_configuration, _In, _Out

from rp2.gain_loss import GainLoss
from rp2.in_transaction import InTransaction
from rp2.input_data import InputData
from rp2.out_transaction import OutTransaction
from rp2.rp2_decimal import ZERO, RP2Decimal
from rp2.tax_engine import compute_tax


# Coins taken from a lot: the unique id of the lot and the amount.
class _Taken(NamedTuple):
    lot_id: str
    amount: RP2Decimal


# The unique ids of the purchases in the period of input_data (from its from date to its to date).
def _get_lot_ids(input_data: InputData) -> List[str]:
    return [lot.unique_id for lot in cast(Iterable[InTransaction], input_data.filtered_in_transaction_set)]


class TestLibraryInterface(AbstractPerWalletTest):
    # RP2 1.7.2 had the dates right after the transactions, so code could pass them by position. The parameter that was added later
    # (in_transaction_2_actual_amount) was in front of the dates at first, so the first date was taken for it, and this call stopped with
    # "Parameter 'in_transaction_2_actual_amount' is not a mapping: 2024-01-01". Example: with one purchase a year from 2023 to 2025, the
    # period from January 1st to December 31st, 2024 has the purchase of 2024 only.
    def test_input_data_dates_by_position(self) -> None:
        history: InputData = self._create_input_data(
            _create_configuration(),
            [
                _In("i1", "2023-06-01T00:00:00+00:00", "Coinbase", "Buy", "100", "1"),
                _In("i2", "2024-06-01T00:00:00+00:00", "Coinbase", "Buy", "200", "1"),
                _In("i3", "2025-06-01T00:00:00+00:00", "Coinbase", "Buy", "300", "1"),
            ],
        )
        transaction_sets = (history.unfiltered_in_transaction_set, history.unfiltered_out_transaction_set, history.unfiltered_intra_transaction_set)

        input_data: InputData = InputData(_ASSET, *transaction_sets, date(2024, 1, 1), date(2024, 12, 31))
        self.assertEqual(input_data.from_date, date(2024, 1, 1))
        self.assertEqual(input_data.to_date, date(2024, 12, 31))
        want_lot_ids: List[str] = ["i2"]
        self.assertEqual(_get_lot_ids(input_data), want_lot_ids)

        # Only the from date by position: the period has no end.
        input_data = InputData(_ASSET, *transaction_sets, date(2024, 1, 1))
        want_lot_ids = ["i2", "i3"]
        self.assertEqual(_get_lot_ids(input_data), want_lot_ids)

    # What the CHANGELOG gives instead of the removed methods of AccountingEngine: take() takes the lots of one taxable event, and
    # compute_tax() those of all of them. Its example: with FIFO, after a purchase of 1 coin (lot i1) and one of 2 coins (lot i2), a sale of 2
    # coins takes 1 coin of i1 and 1 coin of i2, with both.
    def test_replacements_of_the_removed_engine_methods(self) -> None:
        configuration = _create_configuration()
        input_data: InputData = self._create_input_data(
            configuration,
            [
                _In("i1", "2023-06-01T00:00:00+00:00", "Coinbase", "Buy", "100", "1"),
                _In("i2", "2024-06-01T00:00:00+00:00", "Coinbase", "Buy", "200", "2"),
                _Out("o1", "2024-07-01T00:00:00+00:00", "Coinbase", "300", "2"),
            ],
        )
        want: List[_Taken] = [_Taken("i1", RP2Decimal("1")), _Taken("i2", RP2Decimal("1"))]

        engine = self._create_accounting_engine(None)
        engine.initialize(iter(cast(Iterable[InTransaction], input_data.unfiltered_in_transaction_set)))
        sale: OutTransaction = next(iter(cast(Iterable[OutTransaction], input_data.unfiltered_out_transaction_set)))
        result = engine.take(sale, sale.crypto_balance_change)
        taken: List[_Taken] = [_Taken(piece.acquired_lot.unique_id, piece.amount) for piece in result.pieces]
        self.assertEqual(taken, want)
        self.assertEqual(result.missing_amount, ZERO)

        computed_data = compute_tax(configuration, self._create_accounting_engine(None), input_data)
        taken = []
        for gain_loss in cast(Iterable[GainLoss], computed_data.gain_loss_set):
            assert gain_loss.acquired_lot is not None
            taken.append(_Taken(gain_loss.acquired_lot.unique_id, gain_loss.crypto_amount))
        self.assertEqual(taken, want)


if __name__ == "__main__":
    unittest.main()
