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

# R39 of the third review of eprbell/rp2#155: a chronological accounting method plugin can take the lots newest first
# (AcquiredLotCandidatesOrder.NEWER_TO_OLDER, see README.dev.md). The search for the next lot skipped each lot without coins by moving the start
# of the candidates (from_index). That's right for FIFO, whose exhausted lots are always the first ones, but not for a newest-first plugin:
# after the newest lot was used up, the start moved past the oldest lot, which still had coins, and RP2 stopped when that lot was needed, with
# "Total in-transaction crypto value < total taxable crypto value" (RP2 1.7.2 too). Example: lots 1, 2 and 3 of one coin each, and three sales
# of one coin: the plugin took lots 3, 2 and then none. Only universal application uses such a plugin: per-wallet application replaces it
# with the built-in LIFO (see per_wallet_accounting_method.py). The built-in LIFO is feature-based, and wasn't affected.

import random
import unittest
from typing import Dict, List, NamedTuple, Optional, Tuple, cast

from per_wallet_common import AbstractPerWalletTest, _create_configuration, _In, _Out

from rp2.abstract_accounting_method import AbstractAccountingMethod, AbstractChronologicalAccountingMethod, AcquiredLotCandidatesOrder
from rp2.computed_data import ComputedData
from rp2.configuration import Configuration
from rp2.gain_loss import GainLoss
from rp2.in_transaction import InTransaction
from rp2.plugin.accounting_method.fifo import AccountingMethod as AccountingMethodFIFO
from rp2.plugin.accounting_method.lifo import AccountingMethod as AccountingMethodLIFO
from rp2.rp2_decimal import RP2Decimal
from rp2.tax_engine import compute_tax


# A chronological plugin that takes the newest lot first, as README.dev.md documents.
class _NewestFirst(AbstractChronologicalAccountingMethod):
    def lot_candidates_order(self) -> AcquiredLotCandidatesOrder:
        return AcquiredLotCandidatesOrder.NEWER_TO_OLDER


# A pairing of a taxable event with a lot: their unique ids and the coins.
class _Pairing(NamedTuple):
    taxable_event: str
    lot: Optional[str]
    amount: RP2Decimal


# The result of a search for the next lot: the unique id of the lot found (None if none), and the start of the candidates after it.
class _Search(NamedTuple):
    lot: Optional[str]
    from_index: int


class TestNewestFirstPlugin(AbstractPerWalletTest):
    _configuration: Configuration

    @classmethod
    def setUpClass(cls) -> None:
        cls._configuration = _create_configuration(None)

    # The pairings of universal application with the given method, in the order of the taxable events.
    def _pairings(self, method: AbstractAccountingMethod, transactions: List[object]) -> List[_Pairing]:
        computed_data: ComputedData = compute_tax(
            self._configuration, self._create_accounting_engine({1970: method}), self._create_input_data(self._configuration, transactions)
        )
        result: List[_Pairing] = []
        for entry in computed_data.gain_loss_set:
            gain_loss = cast(GainLoss, entry)
            lot = gain_loss.acquired_lot
            result.append(_Pairing(gain_loss.taxable_event.unique_id, lot.unique_id if lot else None, gain_loss.crypto_amount))
        return result

    # The review's example: lots 1, 2 and 3 of one coin each, and three sales of one coin. Before, the third sale found no lot.
    def test_review_example(self) -> None:
        transactions: List[object] = [
            _In("l1", "2024-01-01T00:00:00+00:00", "Coinbase", "Buy", "100", "1"),
            _In("l2", "2024-02-01T00:00:00+00:00", "Coinbase", "Buy", "200", "1"),
            _In("l3", "2024-03-01T00:00:00+00:00", "Coinbase", "Buy", "300", "1"),
            _Out("s1", "2024-04-01T00:00:00+00:00", "Coinbase", "400", "1"),
            _Out("s2", "2024-05-01T00:00:00+00:00", "Coinbase", "400", "1"),
            _Out("s3", "2024-06-01T00:00:00+00:00", "Coinbase", "400", "1"),
        ]
        want_pairings: List[_Pairing] = [_Pairing("s1", "l3", RP2Decimal("1")), _Pairing("s2", "l2", RP2Decimal("1")), _Pairing("s3", "l1", RP2Decimal("1"))]
        self.assertEqual(self._pairings(_NewestFirst(), transactions), want_pairings)

    # The search for the next lot, with three lots of one coin, each taken whole: the search marks the lot it finds as used up, as when a sale
    # takes it all. FIFO finds the lots oldest first, and the start of the candidates moves past each one, so each search starts at the first
    # lot with coins. A newest-first plugin finds them newest first: the start stays at lot 1 until lot 1 is used up too. Before, it moved past
    # lot 1 at the second search, and the third search found nothing.
    def test_start_of_the_candidates(self) -> None:
        lots: List[InTransaction] = [
            InTransaction(
                self._configuration,
                f"2024-0{month}-01T00:00:00+00:00",
                "B1",
                "Coinbase",
                "Bob",
                "Buy",
                RP2Decimal("100"),
                RP2Decimal("1"),
                row=month,
                unique_id=f"l{month}",
            )
            for month in (1, 2, 3)
        ]
        searches: Dict[str, List[_Search]] = {}
        for method in (AccountingMethodFIFO(), _NewestFirst()):
            lot_candidates = method.create_lot_candidates(list(lots), {})
            lot_candidates.set_to_index(len(lots) - 1)
            method_searches: List[_Search] = []
            for _ in range(len(lots) + 1):
                lot_and_amount = method.seek_non_exhausted_acquired_lot(lot_candidates, RP2Decimal("1"))
                method_searches.append(_Search(lot_and_amount.acquired_lot.unique_id if lot_and_amount else None, lot_candidates.from_index))
            searches[type(method).__name__] = method_searches
        want_searches: Dict[str, List[_Search]] = {
            "AccountingMethod": [_Search("l1", 0), _Search("l2", 1), _Search("l3", 2), _Search(None, 3)],
            "_NewestFirst": [_Search("l3", 0), _Search("l2", 0), _Search("l1", 0), _Search(None, 1)],
        }
        self.assertEqual(searches, want_searches)

    # A newest-first plugin pairs like the built-in LIFO, in histories with lots taken partly and purchases between the sales: the example
    # below, and random histories (with a fixed seed). The timestamps differ, so that the tie rules of the built-in LIFO don't apply.
    # Example: lot l1 of 2 coins and l2 of 1 coin, then a sale of 1 coin (l2), lot l3 of 1 coin, a sale of 2 coins (l3, then 1 coin of l1)
    # and a sale of 1 coin (the rest of l1). Before, the second sale moved the start of the candidates past l1 and found no coin for its
    # second coin.
    def test_same_pairings_as_the_built_in_lifo(self) -> None:
        example: List[object] = [
            _In("l1", "2024-01-01T00:00:00+00:00", "Coinbase", "Buy", "100", "2"),
            _In("l2", "2024-02-01T00:00:00+00:00", "Coinbase", "Buy", "200", "1"),
            _Out("s1", "2024-03-01T00:00:00+00:00", "Coinbase", "400", "1"),
            _In("l3", "2024-04-01T00:00:00+00:00", "Coinbase", "Buy", "300", "1"),
            _Out("s2", "2024-05-01T00:00:00+00:00", "Coinbase", "400", "2"),
            _Out("s3", "2024-06-01T00:00:00+00:00", "Coinbase", "400", "1"),
        ]
        want_example_pairings: List[_Pairing] = [
            _Pairing("s1", "l2", RP2Decimal("1")),
            _Pairing("s2", "l3", RP2Decimal("1")),
            _Pairing("s2", "l1", RP2Decimal("1")),
            _Pairing("s3", "l1", RP2Decimal("1")),
        ]
        self.assertEqual(self._pairings(AccountingMethodLIFO(), example), want_example_pairings)
        histories: List[Tuple[str, List[object]]] = [("example", example)]
        generator = random.Random(20261214)
        for history in range(100):
            histories.append((f"random history {history}", self._random_history(generator)))
        for description, transactions in histories:
            with self.subTest(history=description):
                self.assertEqual(self._pairings(_NewestFirst(), transactions), self._pairings(AccountingMethodLIFO(), transactions))

    # A random history of purchases and sales of halves of a coin, one a day, each sale of at most the coins held.
    @staticmethod
    def _random_history(generator: random.Random) -> List[object]:
        transactions: List[object] = []
        halves_held: int = 0
        for day in range(generator.randint(2, 16)):
            timestamp: str = f"2024-01-{day + 1:02d}T00:00:00+00:00"
            if halves_held == 0 or generator.random() < 0.5:
                halves: int = generator.randint(1, 6)
                transactions.append(_In(f"l{day}", timestamp, "Coinbase", "Buy", str(generator.randint(1, 500)), str(halves / 2)))
                halves_held += halves
            else:
                halves = generator.randint(1, halves_held)
                transactions.append(_Out(f"s{day}", timestamp, "Coinbase", "400", str(halves / 2)))
                halves_held -= halves
        return transactions


if __name__ == "__main__":
    unittest.main()
