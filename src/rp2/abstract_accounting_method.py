# Copyright 2021 eprbell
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

# RP2 accounting methods use universal application, not per-wallet application:
# this means there is one queue for each coin across every wallet and exchange
# and the accounting method is applied to each such queue.
# More on this at https://www.forbes.com/sites/shehanchandrasekera/2020/09/17/what-crypto-taxpayers-need-to-know-about-fifo-lifo-hifo-specific-id/

from enum import Enum
from heapq import heappop, heappush
from typing import Dict, List, NamedTuple, Optional, Tuple, Union, cast

from rp2.in_transaction import InTransaction
from rp2.rp2_decimal import ZERO, RP2Decimal
from rp2.rp2_error import RP2RuntimeError, RP2TypeError


class AcquiredLotAndAmount(NamedTuple):
    acquired_lot: InTransaction
    amount: RP2Decimal


class AcquiredLotCandidatesOrder(Enum):
    OLDER_TO_NEWER = "older_to_newer"
    NEWER_TO_OLDER = "newer_to_older"


# Sort key of the feature-based accounting methods of RP2 1.7.2, kept for plugins written for it: the feature of the method (e.g. the
# spot price), then the timestamp and row of the lot itself. The built-in methods use FeatureSortKey instead (see get_lot_sort_key()): the
# lots that per-wallet application creates (for transfers and at the switch) have their own timestamp (when they arrived in the wallet) and
# row (a negative number), so with this key they don't keep the order of the lots they come from when they tie on the feature.
class AcquiredLotSortKey(NamedTuple):
    spot_price: RP2Decimal
    timestamp: float
    internal_id_int: int


# Sort key of the built-in feature-based accounting methods (see get_lot_sort_key()): the feature of the method, then the tie keys.
class FeatureSortKey(NamedTuple):
    feature: RP2Decimal
    acquisition_timestamp: float
    original_row: int
    arrival_timestamp: float
    creation_order: int


# The sort keys that feature-based accounting methods can return. A heap only contains keys of one method, so keys of different types are
# never compared.
LotSortKey = Union[AcquiredLotSortKey, FeatureSortKey]


# The sort key of a lot for a method that takes lots in the order of feature, lowest first: e.g. -spot_price for HIFO (the highest price
# first) or ZERO for a method that orders lots only by date (FIFO and LIFO in a wallet). Lots with the same feature are taken in this order
# (the complete tie rule of the built-in methods):
# 1. by the acquisition time of their original lot, the input lot that their coins come from: the lots that per-wallet application creates
#    for transfers and at the switch (derived lots, see InTransaction.create_derived_lot()) have the acquisition time of their original lot,
#    not the time they arrived in their wallet;
# 2. then by the row of their original lot in the input: so with lots acquired at the same instant the order of the rows decides, and
#    moving rows in the input can change the result.
# 1 and 2 go earliest and lowest first, or latest and highest first if newest_first (LIFO). Only pieces of the same original lot are left
# tied: they have the same acquisition time and cost per coin, so their order doesn't change any amount, only which piece a report names.
# With every method they are taken:
# 3. by the time they arrived in their wallet, earliest first;
# 4. then in the order RP2 created them: it numbers them -1, -2, ... (their row), so -row is that order (for an input lot it's just a
#    unique number: an input lot is never tied with another lot here).
# In universal application every lot is its own original lot, so the order is the one of RP2 1.7.2: the feature, then the lot's timestamp,
# then its row. Example: lots A (row 3) and B (row 4) bought at the same instant and price. HIFO takes A first, and so does per-wallet
# application after the switch, when a wallet holds a piece of each (rows -1 and -2): before, it took B first, because -2 sorts first.
def get_lot_sort_key(feature: RP2Decimal, lot: InTransaction, newest_first: bool = False) -> FeatureSortKey:
    sign: int = -1 if newest_first else 1
    original_lot: InTransaction = lot.original_lot
    return FeatureSortKey(
        feature=feature,
        acquisition_timestamp=sign * lot.cost_basis_timestamp.timestamp(),
        original_row=sign * original_lot.row,
        arrival_timestamp=lot.timestamp.timestamp(),
        creation_order=-lot.row,
    )


# The cost basis per unit of a lot, the feature of the basis methods (hifo_basis and lofo_basis): fiat_in_with_fee / crypto_in of its
# original lot, the cost basis that gains and losses use, with purchase fees and an explicit fiat_in_with_fee of the input. A derived lot
# has a share of the values of its original lot (see InTransaction.create_derived_lot()), so the original lot gives the same cost per unit
# without the rounding of the share. Example: 2 coins bought at $100 each with a $100 fee cost $150 per coin, also for 0.5 coins of them
# that a transfer moved to another wallet.
def get_cost_basis_per_unit(lot: InTransaction) -> RP2Decimal:
    original_lot: InTransaction = lot.original_lot
    return original_lot.fiat_in_with_fee / original_lot.crypto_in


class AbstractAccountingMethodIterator:
    def __next__(self) -> InTransaction:
        raise NotImplementedError("Abstract function")


class ChronologicalAccountingMethodIterator(AbstractAccountingMethodIterator):
    def __init__(self, acquired_lot_list: List[InTransaction], from_index: int, to_index: int, order_type: AcquiredLotCandidatesOrder) -> None:
        self.__acquired_lot_list = acquired_lot_list
        self.__start_index = from_index if order_type == AcquiredLotCandidatesOrder.OLDER_TO_NEWER else to_index
        self.__end_index = to_index if order_type == AcquiredLotCandidatesOrder.OLDER_TO_NEWER else from_index
        self.__step = 1 if order_type == AcquiredLotCandidatesOrder.OLDER_TO_NEWER else -1
        self.__index = self.__start_index
        self.__order_type = order_type

    def _check_index(self) -> bool:
        if self.__order_type == AcquiredLotCandidatesOrder.OLDER_TO_NEWER:
            return self.__index <= self.__end_index
        return self.__index >= self.__end_index

    def __next__(self) -> InTransaction:
        result: Optional[InTransaction] = None
        while self._check_index():
            result = self.__acquired_lot_list[self.__index]
            self.__index += self.__step
            return result
        raise StopIteration(self)


class FeatureBasedAccountingMethodIterator(AbstractAccountingMethodIterator):
    def __init__(self, acquired_lot_heap: List[Tuple[LotSortKey, InTransaction]]) -> None:
        self.__acquired_lot_heap = acquired_lot_heap

    def __next__(self) -> InTransaction:
        while len(self.__acquired_lot_heap) > 0:
            _, result = heappop(self.__acquired_lot_heap)
            return result
        raise StopIteration(self)


class AbstractAcquiredLotCandidates:
    def __init__(
        self,
        accounting_method: "AbstractAccountingMethod",
        acquired_lot_list: List[InTransaction],
        acquired_lot_2_partial_amount: Dict[InTransaction, RP2Decimal],
    ) -> None:
        self._accounting_method: AbstractAccountingMethod = accounting_method
        self.__acquired_lot_list = acquired_lot_list
        self.__acquired_lot_2_partial_amount = acquired_lot_2_partial_amount
        self.__to_index = 0
        self.__from_index = 0

    def set_from_index(self, from_index: int) -> None:
        self.__from_index = from_index

    def set_to_index(self, to_index: int) -> None:
        self.__to_index = to_index  # pylint: disable=unused-private-member

    @property
    def accounting_method(self) -> "AbstractAccountingMethod":
        return self._accounting_method

    @property
    def from_index(self) -> int:
        return self.__from_index

    @property
    def to_index(self) -> int:
        return self.__to_index

    @property
    def acquired_lot_list(self) -> List[InTransaction]:
        return self.__acquired_lot_list

    # CAUTION:
    # - acquired_lot must be the last lot chronologically.
    # - this operation invalidates any outstanding iterator.
    def add_acquired_lot(self, acquired_lot: InTransaction) -> None:
        self.__acquired_lot_list.append(acquired_lot)

    def has_partial_amount(self, acquired_lot: InTransaction) -> bool:
        return acquired_lot in self.__acquired_lot_2_partial_amount

    def get_partial_amount(self, acquired_lot: InTransaction) -> RP2Decimal:
        if not self.has_partial_amount(acquired_lot):
            raise RP2RuntimeError(f"Internal error: acquired lot has no partial amount: {acquired_lot}")
        return self.__acquired_lot_2_partial_amount[acquired_lot]

    def set_partial_amount(self, acquired_lot: InTransaction, amount: RP2Decimal) -> None:
        self.__acquired_lot_2_partial_amount[acquired_lot] = amount

    def clear_partial_amount(self, acquired_lot: InTransaction) -> None:
        self.set_partial_amount(acquired_lot, ZERO)

    def __iter__(self) -> AbstractAccountingMethodIterator:
        return self._accounting_method._create_accounting_method_iterator(self)


class ChronologicalAcquiredLotCandidates(AbstractAcquiredLotCandidates):
    def __init__(
        self,
        accounting_method: "AbstractAccountingMethod",
        acquired_lot_list: List[InTransaction],
        acquired_lot_2_partial_amount: Dict[InTransaction, RP2Decimal],
    ) -> None:
        super().__init__(accounting_method, acquired_lot_list, acquired_lot_2_partial_amount)
        if not isinstance(accounting_method, AbstractChronologicalAccountingMethod):
            raise RP2TypeError(f"Internal error: accounting_method is not of type AbstractChronologicalAccountingMethod, but of type {type(accounting_method)}")


class FeatureBasedAcquiredLotCandidates(AbstractAcquiredLotCandidates):
    _accounting_method: "AbstractFeatureBasedAccountingMethod"

    def __init__(
        self,
        accounting_method: "AbstractAccountingMethod",
        acquired_lot_list: List[InTransaction],
        acquired_lot_2_partial_amount: Dict[InTransaction, RP2Decimal],
    ) -> None:
        super().__init__(accounting_method, acquired_lot_list, acquired_lot_2_partial_amount)
        if not isinstance(accounting_method, AbstractFeatureBasedAccountingMethod):
            raise RP2TypeError(f"Internal error: accounting_method is not of type AbstractFeatureBasedAccountingMethod, but of type {type(accounting_method)}")
        self.__acquired_lot_heap: List[Tuple[LotSortKey, InTransaction]] = []

    def set_to_index(self, to_index: int) -> None:
        # Control how far to advance the iterator, caller is responsible for updating
        for i in range(self.to_index, to_index + 1):
            lot = self.acquired_lot_list[i]
            self._accounting_method.add_selected_lot_to_heap(self.acquired_lot_heap, lot)
        super().set_to_index(to_index)

    @property
    def acquired_lot_heap(self) -> List[Tuple[LotSortKey, InTransaction]]:
        return self.__acquired_lot_heap

    # CAUTION:
    # - acquired_lot must be the last lot chronologically.
    # - this operation invalidates any outstanding iterator.
    def add_acquired_lot(self, acquired_lot: InTransaction) -> None:
        super().add_acquired_lot(acquired_lot)
        accounting_method = cast(AbstractFeatureBasedAccountingMethod, self.accounting_method)
        accounting_method.add_selected_lot_to_heap(self.__acquired_lot_heap, acquired_lot)


class AbstractAccountingMethod:
    def create_lot_candidates(
        self, acquired_lot_list: List[InTransaction], acquired_lot_2_partial_amount: Dict[InTransaction, RP2Decimal]
    ) -> AbstractAcquiredLotCandidates:
        raise NotImplementedError("Abstract function")

    def seek_non_exhausted_acquired_lot(
        self,
        lot_candidates: AbstractAcquiredLotCandidates,
        taxable_event_amount: RP2Decimal,
    ) -> Optional[AcquiredLotAndAmount]:
        raise NotImplementedError("Abstract function")

    @property
    def name(self) -> str:
        return f"{self.__class__.__module__.rsplit('.', 1)[1]}"

    def __repr__(self) -> str:
        return self.name

    def _create_accounting_method_iterator(self, lot_candidates: AbstractAcquiredLotCandidates) -> AbstractAccountingMethodIterator:
        raise NotImplementedError("Abstract function")


class AbstractChronologicalAccountingMethod(AbstractAccountingMethod):
    def create_lot_candidates(
        self, acquired_lot_list: List[InTransaction], acquired_lot_2_partial_amount: Dict[InTransaction, RP2Decimal]
    ) -> ChronologicalAcquiredLotCandidates:
        return ChronologicalAcquiredLotCandidates(self, acquired_lot_list, acquired_lot_2_partial_amount)

    def lot_candidates_order(self) -> AcquiredLotCandidatesOrder:
        raise NotImplementedError("Abstract function")

    def _create_accounting_method_iterator(self, lot_candidates: AbstractAcquiredLotCandidates) -> ChronologicalAccountingMethodIterator:
        return ChronologicalAccountingMethodIterator(
            lot_candidates.acquired_lot_list, lot_candidates.from_index, lot_candidates.to_index, self.lot_candidates_order()
        )

    def seek_non_exhausted_acquired_lot(
        self,
        lot_candidates: AbstractAcquiredLotCandidates,
        taxable_event_amount: RP2Decimal,
    ) -> Optional[AcquiredLotAndAmount]:
        selected_acquired_lot_amount: RP2Decimal = ZERO
        selected_acquired_lot: Optional[InTransaction] = None
        acquired_lot: InTransaction
        if not isinstance(lot_candidates, ChronologicalAcquiredLotCandidates):
            raise RP2TypeError(f"Internal error: lot_candidates is not of type ChronologicalAcquiredLotCandidates, but of type {type(lot_candidates)}")
        # The FIFO plugin features linear complexity by setting lot_candidates from_index to the first non-exhausted lot (to_index is set in the caller).
        # As FIFO ensures no non-exhausted lots can exist to the left of this index, this approach is O(n).
        for acquired_lot in lot_candidates:
            acquired_lot_amount: RP2Decimal = ZERO
            if not lot_candidates.has_partial_amount(acquired_lot):
                acquired_lot_amount = acquired_lot.crypto_in
            elif lot_candidates.get_partial_amount(acquired_lot) > ZERO:
                acquired_lot_amount = lot_candidates.get_partial_amount(acquired_lot)
            else:
                # The acquired lot has no coins left: it's skipped. If it's the first lot of the candidates (at from_index), the candidates can
                # start after it, since a lot never gets coins back. With OLDER_TO_NEWER (FIFO) the exhausted lots are always the first ones, so
                # each one moves from_index. With NEWER_TO_OLDER they can be anywhere: e.g. with lots 1, 2 and 3 (oldest first), after lot 3 is
                # used up the next search meets it first, while lot 1 is still at from_index with its coins. Before (R39 of the third review of
                # eprbell/rp2#155, also in RP2 1.7.2), every exhausted lot moved from_index, so lot 1 was left out of the candidates and RP2
                # stopped when it was needed.
                if acquired_lot is lot_candidates.acquired_lot_list[lot_candidates.from_index]:
                    lot_candidates.set_from_index(lot_candidates.from_index + 1)
                continue

            selected_acquired_lot_amount = acquired_lot_amount
            selected_acquired_lot = acquired_lot
            break

        if selected_acquired_lot_amount > ZERO and selected_acquired_lot:
            lot_candidates.clear_partial_amount(selected_acquired_lot)
            return AcquiredLotAndAmount(acquired_lot=selected_acquired_lot, amount=selected_acquired_lot_amount)
        return None


class AbstractFeatureBasedAccountingMethod(AbstractAccountingMethod):
    def create_lot_candidates(
        self, acquired_lot_list: List[InTransaction], acquired_lot_2_partial_amount: Dict[InTransaction, RP2Decimal]
    ) -> FeatureBasedAcquiredLotCandidates:
        return FeatureBasedAcquiredLotCandidates(self, acquired_lot_list, acquired_lot_2_partial_amount)

    def add_selected_lot_to_heap(self, heap: List[Tuple[LotSortKey, InTransaction]], lot: InTransaction) -> None:
        heap_item = (self.sort_key(lot), lot)
        heappush(heap, heap_item)

    def sort_key(self, lot: InTransaction) -> LotSortKey:
        raise NotImplementedError("Abstract function")

    def _create_accounting_method_iterator(self, lot_candidates: AbstractAcquiredLotCandidates) -> FeatureBasedAccountingMethodIterator:
        if not isinstance(lot_candidates, FeatureBasedAcquiredLotCandidates):
            raise RP2TypeError(f"Internal error: lot_candidates is not of type FeatureBasedAcquiredLotCandidates, but of type {type(lot_candidates)}")
        return FeatureBasedAccountingMethodIterator(lot_candidates.acquired_lot_heap)

    def seek_non_exhausted_acquired_lot(
        self,
        lot_candidates: AbstractAcquiredLotCandidates,
        taxable_event_amount: RP2Decimal,
    ) -> Optional[AcquiredLotAndAmount]:
        selected_acquired_lot_amount: RP2Decimal = ZERO
        selected_acquired_lot: Optional[InTransaction] = None
        acquired_lot: InTransaction
        if not isinstance(lot_candidates, FeatureBasedAcquiredLotCandidates):
            raise RP2TypeError(f"Internal error: lot_candidates is not of type FeatureBasedAcquiredLotCandidates, but of type {type(lot_candidates)}")
        # This plugin features O(n * log(m)) complexity, where n is the number
        # of transactions and m is the number of unexhausted acquisition lots.
        for acquired_lot in lot_candidates:
            acquired_lot_amount: RP2Decimal = ZERO
            if not lot_candidates.has_partial_amount(acquired_lot):
                acquired_lot_amount = acquired_lot.crypto_in
            elif lot_candidates.get_partial_amount(acquired_lot) > ZERO:
                acquired_lot_amount = lot_candidates.get_partial_amount(acquired_lot)
            else:
                # The acquired lot has zero partial amount
                continue

            selected_acquired_lot_amount = acquired_lot_amount
            selected_acquired_lot = acquired_lot
            break

        if selected_acquired_lot_amount > ZERO and selected_acquired_lot:
            lot_candidates.clear_partial_amount(selected_acquired_lot)
            self.add_selected_lot_to_heap(lot_candidates.acquired_lot_heap, selected_acquired_lot)
            return AcquiredLotAndAmount(acquired_lot=selected_acquired_lot, amount=selected_acquired_lot_amount)
        return None
