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

# The two module-level rules that per-wallet application shares (R13): which accounting method per-wallet application uses for a configured
# one (used by both TransferAnalyzer and UnusedBasisAllocator), and how a method name becomes a method (used by the command line and by the
# per-wallet tax engine).

import unittest
from datetime import datetime, timezone
from typing import List, cast

from per_wallet_common import _create_configuration

from rp2.abstract_accounting_method import (
    AbstractAccountingMethod,
    AbstractChronologicalAccountingMethod,
    AbstractFeatureBasedAccountingMethod,
    AcquiredLotCandidatesOrder,
    FeatureSortKey,
    get_lot_sort_key,
)
from rp2.account import Account
from rp2.accounting_method_loader import load_accounting_method
from rp2.acquisition_date_fifo import AcquisitionDateFifo
from rp2.in_transaction import InTransaction
from rp2.per_wallet_accounting_method import get_acquisition_date_accounting_method
from rp2.plugin.accounting_method.fifo import AccountingMethod as AccountingMethodFIFO
from rp2.plugin.accounting_method.hifo import AccountingMethod as AccountingMethodHIFO
from rp2.plugin.accounting_method.hifo_basis import AccountingMethod as AccountingMethodHIFOBasis
from rp2.plugin.accounting_method.lifo import AccountingMethod as AccountingMethodLIFO
from rp2.plugin.accounting_method.lofo import AccountingMethod as AccountingMethodLOFO
from rp2.plugin.accounting_method.lofo_basis import AccountingMethod as AccountingMethodLOFOBasis
from rp2.rp2_decimal import ZERO, RP2Decimal
from rp2.rp2_error import RP2TypeError, RP2ValueError


# A chronological method that selects the newest lot first: per-wallet application replaces it with the feature-based LIFO, which sorts lots
# by original acquisition date.
class _ChronologicalNewestFirst(AbstractChronologicalAccountingMethod):
    def lot_candidates_order(self) -> AcquiredLotCandidatesOrder:
        return AcquiredLotCandidatesOrder.NEWER_TO_OLDER


class TestPerWalletAccountingMethod(unittest.TestCase):
    def test_get_acquisition_date_accounting_method(self) -> None:
        # FIFO selects lots by position, i.e. by arrival in the wallet: per-wallet application uses FIFO by acquisition date instead.
        per_wallet_fifo = get_acquisition_date_accounting_method(AccountingMethodFIFO())
        self.assertIsInstance(per_wallet_fifo, AcquisitionDateFifo)
        self.assertEqual(per_wallet_fifo.name, "fifo")
        self.assertIsInstance(get_acquisition_date_accounting_method(_ChronologicalNewestFirst()), AccountingMethodLIFO)
        # Feature-based methods sort lots by a feature of the lot (price or acquisition date): they are used as they are.
        for method in (AccountingMethodHIFO(), AccountingMethodLOFO(), AccountingMethodLIFO()):
            with self.subTest(method=method.name):
                self.assertIs(get_acquisition_date_accounting_method(method), method)
        with self.assertRaisesRegex(RP2TypeError, "Unsupported accounting method for per-wallet application"):
            get_acquisition_date_accounting_method(AbstractAccountingMethod())

    # R13 and R08 of the second review of eprbell/rp2#155: the sort key of the built-in feature-based methods (get_lot_sort_key()). Ties on
    # the feature are broken with the acquisition time and the row of the original lot (newest_first, as LIFO does, reverses them), then
    # with the arrival time of the lot and the order in which RP2 created it, which only pieces of the same original lot get to (earliest
    # first with every method). Lots, all at the same price: e (row 5) and a (row 7) bought on 2024-03-01, b (row 3) bought on 2025-01-15,
    # and pieces that arrived on Coinbase on 2025-02-01: f of e, c and d of a (c created before d, so d has the lower row).
    def test_feature_sort_key(self) -> None:
        configuration = _create_configuration()
        arrival: datetime = datetime(2025, 2, 1, tzinfo=timezone.utc)

        def lot(timestamp: str, row: int) -> InTransaction:
            return InTransaction(configuration, timestamp, "B1", "Kraken", "Bob", "Buy", RP2Decimal("100"), RP2Decimal("1"), row=row)

        def piece(source_lot: InTransaction) -> InTransaction:
            return InTransaction.create_derived_lot(source_lot, RP2Decimal("0.5"), arrival, Account("Coinbase", "Bob"), source_lot, "")

        a = lot("2024-03-01T00:00:00+00:00", 7)
        b = lot("2025-01-15T00:00:00+00:00", 3)
        e = lot("2024-03-01T00:00:00+00:00", 5)
        c = piece(a)
        d = piece(a)
        f = piece(e)
        # A piece takes the acquisition time and the row of its original lot, then its own arrival time and -row (its creation order).
        self.assertEqual(get_lot_sort_key(RP2Decimal("-100"), c), FeatureSortKey(RP2Decimal("-100"), a.timestamp.timestamp(), 7, arrival.timestamp(), -c.row))
        self.assertEqual(get_lot_sort_key(ZERO, c, newest_first=True), FeatureSortKey(ZERO, -a.timestamp.timestamp(), -7, arrival.timestamp(), -c.row))
        lots: List[InTransaction] = [b, d, a, f, c, e]
        oldest_first: List[InTransaction] = [e, f, a, c, d, b]
        methods: List[AbstractFeatureBasedAccountingMethod] = [AcquisitionDateFifo(), AccountingMethodHIFO(), AccountingMethodLOFO()]
        for method in methods:
            with self.subTest(method=type(method).__module__):
                self.assertIsInstance(method.sort_key(c), FeatureSortKey)
                got: List[InTransaction] = sorted(lots, key=method.sort_key)
                self.assertEqual(got, oldest_first)
        # LIFO: the latest acquisition first, then the highest row of the original lot, then pieces in the same order as with the others.
        got_with_lifo: List[InTransaction] = sorted(lots, key=AccountingMethodLIFO().sort_key)
        newest_first: List[InTransaction] = [b, a, c, d, e, f]
        self.assertEqual(got_with_lifo, newest_first)

    def test_load_accounting_method(self) -> None:
        for name, method_class in (
            ("fifo", AccountingMethodFIFO),
            ("hifo", AccountingMethodHIFO),
            ("lifo", AccountingMethodLIFO),
            ("lofo", AccountingMethodLOFO),
            ("hifo_basis", AccountingMethodHIFOBasis),
            ("lofo_basis", AccountingMethodLOFOBasis),
        ):
            with self.subTest(name=name):
                method = load_accounting_method(name)
                self.assertIsInstance(method, method_class)
                self.assertEqual(method.name, name)
        with self.assertRaisesRegex(RP2ValueError, "Invalid/unsupported accounting method: fifi"):
            load_accounting_method("fifi")
        with self.assertRaisesRegex(RP2TypeError, "not a non-empty string"):
            load_accounting_method(cast(str, None))


if __name__ == "__main__":
    unittest.main()
