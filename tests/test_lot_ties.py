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

# R13 and R08 of the second review of eprbell/rp2#155: lots that tie in the order of an accounting method (e.g. two lots bought at the same
# instant for FIFO, or at the same price for HIFO) are taken in the order of their original lots, the input lots that their coins come
# from (see get_lot_sort_key()). So per-wallet application takes the same lot as universal application when both can choose from the same
# lots. Before, the lots that per-wallet application creates (for transfers and at the switch) broke ties with their own timestamp (when they
# arrived in the wallet) and row (a negative number that decreases as RP2 creates lots), so they could be taken in another order: e.g. with
# FIFO and two coins bought at the same instant, A (row 1) then B (row 2), universal application sold A and per-wallet application, after
# the switch, sold B.

import unittest
from typing import Dict, List, NamedTuple, Tuple, cast

from per_wallet_common import _COINBASE, _KRAKEN, AbstractPerWalletTest, _allocation_config, _create_configuration, _In, _Intra, _Out

from rp2.abstract_accounting_method import AbstractAccountingMethod
from rp2.computed_data import ComputedData
from rp2.configuration import Configuration
from rp2.gain_loss import GainLoss
from rp2.plugin.accounting_method.fifo import AccountingMethod as AccountingMethodFIFO
from rp2.plugin.accounting_method.hifo import AccountingMethod as AccountingMethodHIFO
from rp2.plugin.accounting_method.lifo import AccountingMethod as AccountingMethodLIFO
from rp2.plugin.accounting_method.lofo import AccountingMethod as AccountingMethodLOFO
from rp2.rp2_decimal import ZERO, RP2Decimal
from rp2.tax_engine import compute_tax, compute_tax_per_wallet

_METHODS: Dict[str, AbstractAccountingMethod] = {
    "fifo": AccountingMethodFIFO(),
    "lifo": AccountingMethodLIFO(),
    "hifo": AccountingMethodHIFO(),
    "lofo": AccountingMethodLOFO(),
}


# A piece of a lot that a taxable event took: the unique id of its original lot, the day the piece arrived in its wallet (for an input lot,
# the day it was bought) and its coins.
class _Piece(NamedTuple):
    lot: str
    arrival: str
    crypto_amount: RP2Decimal


# The pieces of lots that the taxable event took, in the order it took them.
def _pieces(computed_data: ComputedData, taxable_event: str) -> List[_Piece]:
    result: List[_Piece] = []
    for entry in computed_data.gain_loss_set:
        gain_loss = cast(GainLoss, entry)
        if gain_loss.taxable_event.unique_id == taxable_event and gain_loss.acquired_lot is not None:
            lot = gain_loss.acquired_lot
            result.append(_Piece(lot.original_lot.unique_id, lot.timestamp.date().isoformat(), gain_loss.crypto_amount))
    return result


# The coins and the cost basis that the taxable event took from each original lot: universal and per-wallet application can split them in
# different pieces (e.g. at the switch), but they take the same coins from the same lots when they choose the same lots.
def _by_original_lot(computed_data: ComputedData, taxable_event: str) -> Dict[str, Tuple[RP2Decimal, RP2Decimal]]:
    result: Dict[str, Tuple[RP2Decimal, RP2Decimal]] = {}
    for entry in computed_data.gain_loss_set:
        gain_loss = cast(GainLoss, entry)
        if gain_loss.taxable_event.unique_id == taxable_event and gain_loss.acquired_lot is not None:
            lot = gain_loss.acquired_lot.original_lot.unique_id
            coins, cost_basis = result.get(lot, (ZERO, ZERO))
            result[lot] = (coins + gain_loss.crypto_amount, cost_basis + gain_loss.fiat_cost_basis)
    return result


class TestLotTies(AbstractPerWalletTest):
    def _compute_both(self, configuration: Configuration, method: AbstractAccountingMethod, transactions: List[object]) -> Tuple[ComputedData, ComputedData]:
        universal = compute_tax(configuration, self._create_accounting_engine({1970: method}), self._create_input_data(configuration, transactions))
        per_wallet = compute_tax_per_wallet(configuration, self._create_accounting_engine({1970: method}), self._create_input_data(configuration, transactions))
        return universal, per_wallet

    # The example of the review: two coins bought at the same instant and price, A (row 1) then B (row 2), and a sale of 1 coin in 2025, after
    # the switch, with each method and after an opening allocation with each method. Universal application sells A (B with LIFO, which takes
    # the highest row first), and so does per-wallet application. Before, per-wallet application took the piece with the lower row, so the
    # result depended on the order in which the allocation created the pieces: after a FIFO, HIFO or LOFO allocation (A's piece first, row
    # -1, then B's, row -2) it sold B with FIFO, HIFO and LOFO and A with LIFO, and it matched only after a LIFO allocation.
    def test_same_instant_lots_after_the_switch(self) -> None:
        transactions: List[object] = [
            _In("A", "2024-01-01T00:00:00+00:00", "Coinbase", "Buy", "100", "1"),
            _In("B", "2024-01-01T00:00:00+00:00", "Coinbase", "Buy", "100", "1"),
            _Out("S", "2025-03-01T00:00:00+00:00", "Coinbase", "300", "1"),
        ]
        for method_name, method in _METHODS.items():
            sold: str = "B" if method_name == "lifo" else "A"
            for allocation_method_name in _METHODS:
                with self.subTest(method=method_name, allocation_method=allocation_method_name):
                    configuration = _create_configuration(_allocation_config((_COINBASE,), allocation_method_name))
                    universal, per_wallet = self._compute_both(configuration, method, transactions)
                    want_universal: List[_Piece] = [_Piece(sold, "2024-01-01", RP2Decimal("1"))]
                    want_per_wallet: List[_Piece] = [_Piece(sold, "2025-01-01", RP2Decimal("1"))]
                    self.assertEqual(_pieces(universal, "S"), want_universal)
                    self.assertEqual(_pieces(per_wallet, "S"), want_per_wallet)

    # Two coins bought at the same price, A on Kraken on January 2nd, 2025 (row 1) and B on Coinbase on January 3rd (row 2). A moves to
    # Coinbase on February 1st, then Coinbase sells 1 coin. The coins tie on price, so HIFO and LOFO sell A, acquired first, as universal
    # application does (FIFO sells A and LIFO B). Before, HIFO and LOFO sold B: they broke the tie with the day each lot arrived in Coinbase,
    # and A arrived after B was bought.
    def test_same_price_lots_after_a_transfer(self) -> None:
        transactions: List[object] = [
            _In("A", "2025-01-02T00:00:00+00:00", "Kraken", "Buy", "100", "1"),
            _In("B", "2025-01-03T00:00:00+00:00", "Coinbase", "Buy", "100", "1"),
            _Intra("T", "2025-02-01T00:00:00+00:00", "Kraken", "Coinbase", "100", "1", "1"),
            _Out("S", "2025-03-01T00:00:00+00:00", "Coinbase", "300", "1"),
        ]
        configuration = _create_configuration()
        for method_name, method in _METHODS.items():
            with self.subTest(method=method_name):
                universal, per_wallet = self._compute_both(configuration, method, transactions)
                want: List[_Piece] = [_Piece("B", "2025-01-03", RP2Decimal("1"))] if method_name == "lifo" else [_Piece("A", "2025-01-02", RP2Decimal("1"))]
                self.assertEqual(_pieces(universal, "S"), want)
                # In per-wallet application the coin of A is in the lot that the transfer created in Coinbase, which arrived on February 1st.
                want_per_wallet: List[_Piece] = [_Piece(piece.lot, "2025-02-01", piece.crypto_amount) if piece.lot == "A" else piece for piece in want]
                self.assertEqual(_pieces(per_wallet, "S"), want_per_wallet)

    # Pieces of different original lots are taken in the order of their original lots, and pieces of the same original lot in the order in
    # which they arrived in the wallet, with every method. A (2 coins at $100, row 1) and B (1 coin at $200, row 2) are bought on Coinbase at
    # the same instant in 2024, and 1 coin moves to Kraken. At the switch, with FIFO and the wallet order Kraken, Coinbase, Kraken gets 1 coin
    # of A, and Coinbase the other coin of A and the coin of B. On February 1st, 2025 Kraken sends its coin of A back to Coinbase, which then
    # holds 2 pieces of A (arrived on January 1st and on February 1st) and 1 of B, and sells 1.5 coins:
    # - FIFO takes the piece of A that arrived first, then half of the other: 1.5 coins of A for $150, as in universal application;
    # - LIFO takes B, then half of the piece of A that arrived first: 1 coin of B and 0.5 of A for $250, as in universal application.
    # Before, FIFO took B and half of a piece of A ($250), because the piece of B had a lower row than the piece of A that arrived with it,
    # and LIFO took a piece of A and half of B ($200).
    def test_pieces_of_one_original_lot(self) -> None:
        transactions: List[object] = [
            _In("A", "2024-01-01T00:00:00+00:00", "Coinbase", "Buy", "100", "2"),
            _In("B", "2024-01-01T00:00:00+00:00", "Coinbase", "Buy", "200", "1"),
            _Intra("T1", "2024-06-01T00:00:00+00:00", "Coinbase", "Kraken", "150", "1", "1"),
            _Intra("T2", "2025-02-01T00:00:00+00:00", "Kraken", "Coinbase", "150", "1", "1"),
            _Out("S", "2025-03-01T00:00:00+00:00", "Coinbase", "300", "1.5"),
        ]
        configuration = _create_configuration(_allocation_config((_KRAKEN, _COINBASE), "fifo"))
        for method_name, want_pieces, want_lots in (
            (
                "fifo",
                [_Piece("A", "2025-01-01", RP2Decimal("1")), _Piece("A", "2025-02-01", RP2Decimal("0.5"))],
                {"A": (RP2Decimal("1.5"), RP2Decimal("150"))},
            ),
            (
                "lifo",
                [_Piece("B", "2025-01-01", RP2Decimal("1")), _Piece("A", "2025-01-01", RP2Decimal("0.5"))],
                {"B": (RP2Decimal("1"), RP2Decimal("200")), "A": (RP2Decimal("0.5"), RP2Decimal("50"))},
            ),
        ):
            with self.subTest(method=method_name):
                universal, per_wallet = self._compute_both(configuration, _METHODS[method_name], transactions)
                self.assertEqual(_pieces(per_wallet, "S"), want_pieces)
                self.assertEqual(_by_original_lot(per_wallet, "S"), want_lots)
                self.assertEqual(_by_original_lot(universal, "S"), want_lots)

    # The limit of the tie rule: lots of different original lots that tie on everything except the row are taken in the order of the rows,
    # so moving rows in the input can change the result. A and B are bought at the same instant and price, but A has a $50 fee: at the
    # switch, with HIFO and the wallet order Kraken, Coinbase, Kraken gets the lot in the first row and its cost basis.
    def test_row_decides_ties_of_different_lots(self) -> None:
        a: _In = _In("A", "2024-01-01T00:00:00+00:00", "Coinbase", "Buy", "100", "1", fiat_fee="50")
        b: _In = _In("B", "2024-01-01T00:00:00+00:00", "Coinbase", "Buy", "100", "1")
        rest: List[object] = [
            _Intra("T", "2024-06-01T00:00:00+00:00", "Coinbase", "Kraken", "150", "1", "1"),
            _In("C", "2025-02-01T00:00:00+00:00", "Coinbase", "Buy", "100", "1"),
        ]
        configuration = _create_configuration(_allocation_config((_KRAKEN, _COINBASE), "hifo"))
        for first, second in ((a, b), (b, a)):
            with self.subTest(first_row=first.unique_id):
                transactions: List[object] = [first, second, *rest]
                per_wallet = compute_tax_per_wallet(
                    configuration, self._create_accounting_engine({1970: AccountingMethodHIFO()}), self._create_input_data(configuration, transactions)
                )
                allocation = per_wallet.opening_allocation
                assert allocation is not None
                kraken_lots: List[str] = [lot.original_lot.unique_id for lot in allocation.get_allocated_lots(_KRAKEN)]
                want_kraken_lots: List[str] = [first.unique_id]
                self.assertEqual(kraken_lots, want_kraken_lots)


if __name__ == "__main__":
    unittest.main()
