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

# R10 of the second review of eprbell/rp2#155 (basis reconciliation): the allocation at the switch to per-wallet application must assign all
# the unused basis, not only all the unused units. RP2 already checked the units (the wallets at the switch hold the units of the unused
# lots): it now also checks that the cost basis of the allocated lot pieces is the cost basis of the unused lots. The check is a safety
# net: R19 fixed the known cause of a mismatch, derived lots that didn't keep their share of a stated total. The test brings that bug back
# and shows that the check stops the computation.
# The example: 1 B1 bought on Coinbase on June 1st, 2024 at $100 plus a $1 fee, with a stated total (fiat_in_with_fee) of $105: its unused
# basis at the switch is $105. Before R19 the piece allocated to Coinbase got $101.

import unittest
from datetime import datetime
from unittest.mock import patch

from per_wallet_common import AbstractPerWalletTest, _create_configuration, _In

from rp2.abstract_transaction import AbstractTransaction
from rp2.account import Account
from rp2.in_transaction import InTransaction
from rp2.rp2_decimal import RP2Decimal
from rp2.rp2_error import RP2RuntimeError
from rp2.tax_engine import compute_tax_per_wallet


class TestAllocationBasisCheck(AbstractPerWalletTest):
    def test_basis_mismatch_stops_the_allocation(self) -> None:
        configuration = _create_configuration()
        purchase = _In("i1", "2024-06-01T15:00:00+00:00", "Coinbase", "Buy", "100", "1", fiat_fee="1", fiat_in_with_fee="105")
        input_data = self._create_input_data(configuration, [purchase])

        computed_data = compute_tax_per_wallet(configuration, self._create_accounting_engine(None), input_data)
        opening_allocation = computed_data.opening_allocation
        if opening_allocation is None:
            self.fail("No opening allocation")
        self.assertEqual(opening_allocation.unused_cost_basis, RP2Decimal("105"))
        self.assertEqual(opening_allocation.allocated_cost_basis, RP2Decimal("105"))

        # create_derived_lot() as it was before R19: the cost basis of the derived lot is recomputed as fiat_in_no_fee + fiat_fee ($101),
        # instead of being its share of the stated total of the source lot ($105).
        create_derived_lot = InTransaction.create_derived_lot

        def create_derived_lot_before_r19(
            source_lot: InTransaction, amount: RP2Decimal, timestamp: datetime, account: Account, origin: AbstractTransaction, notes: str
        ) -> InTransaction:
            lot = create_derived_lot(source_lot, amount, timestamp, account, origin, notes)
            return InTransaction(
                configuration=lot.configuration,
                timestamp=lot.timestamp.isoformat(),
                asset=lot.asset,
                exchange=lot.exchange,
                holder=lot.holder,
                transaction_type=lot.transaction_type.value,
                spot_price=lot.spot_price,
                crypto_in=lot.crypto_in,
                fiat_in_no_fee=lot.fiat_in_no_fee,
                fiat_in_with_fee=lot.fiat_in_no_fee + lot.fiat_fee,
                fiat_fee=lot.fiat_fee,
                row=lot.row,
                unique_id=lot.unique_id,
                notes=lot.notes,
                from_lot=source_lot,
                cost_basis_timestamp=lot.cost_basis_timestamp.isoformat(),
                origin=origin,
            )

        with patch.object(InTransaction, "create_derived_lot", side_effect=create_derived_lot_before_r19):
            with self.assertRaisesRegex(
                RP2RuntimeError,
                r"Internal error: B1: the lot pieces allocated at the switch to per-wallet application \(2025-01-01 00:00:00\+00:00\) have a "
                r"cost basis of 101, but the unused lots have 105 \(their units match: 1\)",
            ):
                compute_tax_per_wallet(configuration, self._create_accounting_engine(None), input_data)


if __name__ == "__main__":
    unittest.main()
