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

# C16 of the third review of eprbell/rp2#155: RP2 computes coin amounts with 13 decimals (see RP2Decimal), so the fee of a transfer
# (crypto_sent - crypto_received) of fewer coins than that is zero, whatever its value: the transfer has no fee and isn't taxable. Before (and
# in RP2 1.7.2), IntraTransaction.is_taxable() also looked at the value of the fee: a fee of 0.00000000000004 coins at $100,000, worth
# $0.000000004, made the transfer a taxable event, but neither application computed a gain or loss for it, because both take lots only for
# amounts that aren't zero at 13 decimals. A fee of coins worth nothing (R20 of the second review) is still a disposal, with a gain or loss.
# The examples need amounts with more than 11 decimals, which only the Python API accepts (the input parser reads 11).

import unittest
from typing import List, Tuple

from per_wallet_common import _UTC, AbstractPerWalletTest, _create_configuration, _GainLoss, _GainLossTuple, _In, _Intra

from rp2.abstract_transaction import AbstractTransaction
from rp2.computed_data import ComputedData
from rp2.gain_loss import GainLoss
from rp2.intra_transaction import IntraTransaction
from rp2.tax_engine import compute_tax, compute_tax_per_wallet

# The years of the tests: 2024 is in universal application, 2025 in per-wallet application (the switch of the US is on January 1, 2025).
_YEARS: Tuple[int, ...] = (2024, 2025)


class TestTransferFeePrecision(AbstractPerWalletTest):
    # Buys 2 coins at $100,000 on Coinbase on January 10 of the given year, sends crypto_sent coins to Kraken on February 1, which receives 1,
    # at the given spot price, and computes the taxes. Returns the transfer, the unique ids of the taxable events and the gain/losses.
    def _compute(self, year: int, spot_price: str, crypto_sent: str) -> Tuple[IntraTransaction, List[str], List[_GainLossTuple]]:
        configuration = _create_configuration(_UTC)
        transactions: List[object] = [
            _In("i1", f"{year}-01-10T00:00:00+00:00", "Coinbase", "Buy", "100000", "2"),
            _Intra("t1", f"{year}-02-01T00:00:00+00:00", "Coinbase", "Kraken", spot_price, crypto_sent, "1"),
        ]
        input_data = self._create_input_data(configuration, transactions)
        transfer = list(input_data.unfiltered_intra_transaction_set)[0]
        if not isinstance(transfer, IntraTransaction):
            raise TypeError(f"Not a transfer: {transfer}")
        computed_data: ComputedData
        if year >= 2025:
            computed_data = compute_tax_per_wallet(configuration, self._create_accounting_engine(None), input_data)
        else:
            computed_data = compute_tax(configuration, self._create_accounting_engine(None), input_data)
        taxable_events: List[str] = [str(event.unique_id) for event in computed_data.taxable_event_set if isinstance(event, AbstractTransaction)]
        gain_losses: List[_GainLossTuple] = self._to_tuples([gain_loss for gain_loss in computed_data.gain_loss_set if isinstance(gain_loss, GainLoss)])
        return transfer, taxable_events, gain_losses

    # A transfer is taxable if and only if its fee disposes of coins, with a gain or loss, in both applications:
    # - the example of the review: a fee of 0.00000000000004 coins at $100,000 (worth $0.000000004) is zero at RP2's precision, so the transfer
    #   isn't taxable and has no gain or loss. Before, it was a taxable event without a gain or loss;
    # - a fee of 13 decimals, 0.0000000000001 coins at $150,000: a gain of $0.000000005 (the coins cost $0.00000001);
    # - a fee of coins worth nothing (R20): 0.004 coins at $0.00000000001, worth $0.00000000000004, which is zero for RP2, while they cost $400:
    #   a $400 loss.
    def test_taxable_only_with_a_gain_or_loss(self) -> None:
        cases: List[Tuple[str, str, List[_GainLoss]]] = [
            ("100000", "1.00000000000004", []),
            ("150000", "1.0000000000001", [_GainLoss("t1", "i1", "0.0000000000001", "0.00000001", "0.000000005", False)]),
            ("0.00000000001", "1.004", [_GainLoss("t1", "i1", "0.004", "400", "-400", False)]),
        ]
        for year in _YEARS:
            for spot_price, crypto_sent, want in cases:
                with self.subTest(year=year, crypto_sent=crypto_sent):
                    transfer, taxable_events, gain_losses = self._compute(year, spot_price, crypto_sent)
                    self.assertEqual(gain_losses, self._want_tuples(want))
                    self.assertEqual(transfer.is_taxable(), bool(want))
                    want_taxable_events: List[str] = ["t1"] if want else []
                    self.assertEqual(taxable_events, want_taxable_events)


if __name__ == "__main__":
    unittest.main()
