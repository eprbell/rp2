# Copyright 2025 eprbell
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

from datetime import datetime
from decimal import Decimal
from typing import Dict, List, NoReturn, Optional

from rp2.abstract_accounting_method import AbstractAccountingMethod, LotSortKey
from rp2.account import Account
from rp2.configuration import Configuration
from rp2.in_transaction import InTransaction
from rp2.logger import LOGGER
from rp2.opening_allocation import OpeningAllocation, UnusedLot
from rp2.per_wallet_policy import describe_balances, get_per_wallet_policy, get_policy_accounting_method, get_policy_allocation_rule
from rp2.rp2_decimal import CRYPTO_DECIMAL_MASK, CRYPTO_DECIMALS, ZERO, RP2Decimal
from rp2.rp2_error import RP2RuntimeError, RP2TypeError, RP2ValueError


# UnusedBasisAllocator implements the transition from universal to per-wallet application: it assigns the lots that are still unused (under
# universal application) at the switch instant to the wallets that actually hold the funds at that instant, with a rule:
# 1) sort the unused lots with an accounting method (e.g. FIFO: oldest first);
# 2) fill the wallets in an order, each one up to its balance at the switch.
# The country's per-wallet policy chooses the rule, given the one configured for the asset (see AbstractPerWalletPolicy.get_allocation_rule()):
# e.g. the US applies the "global allocation" of Rev. Proc. 2024-28, a rule that the taxpayer must have recorded before the switch.
# Each allocated lot piece becomes an artificial InTransaction at the switch instant, in the wallet it was allocated to: it points to the
# original lot (from_lot) and keeps its per-unit cost basis and acquisition date. They represent pieces of the lots of the input, not new
# purchases nor transfers: they are never income (see InTransaction.is_earning()) and reports refer to their original lot. The result of the
# allocation, with everything the opening allocation report needs, is an OpeningAllocation. The specific-unit allocation of Rev. Proc.
# 2024-28 is not supported.
class UnusedBasisAllocator:
    # allocation_method and wallet_order are the configured rule of the asset (None and empty if not configured), and allocation_method_field
    # and wallet_order_field are the names of the configuration fields they come from (e.g. unused_basis_allocation_wallet_order.BTC), which
    # the opening allocation report shows.
    def __init__(
        self,
        configuration: Configuration,
        asset: str,
        switch_timestamp: datetime,
        unused_lots: List[UnusedLot],
        account_2_balance: Dict[Account, RP2Decimal],
        allocation_method: Optional[AbstractAccountingMethod],
        wallet_order: List[Account],
        allocation_method_field: Optional[str] = None,
        wallet_order_field: Optional[str] = None,
    ) -> None:
        # The allocated lots get the configuration of the lots they come from (see InTransaction.create_derived_lot()).
        Configuration.type_check("configuration", configuration)
        # The allocation rule and the order of the lots come from the per-wallet rules of the country (an error if it has none).
        self.__country = configuration.country
        self.__per_wallet_policy = get_per_wallet_policy(configuration.country)
        self.__asset = Configuration.type_check_string("asset", asset)
        if not isinstance(switch_timestamp, datetime) or switch_timestamp.tzinfo is None:
            raise RP2TypeError(f"Parameter 'switch_timestamp' is not a timezone-aware datetime: {switch_timestamp}")
        self.__switch_timestamp = switch_timestamp
        # The lists and the dictionary are copied (and checked): changing the caller's ones later doesn't change the allocation.
        for unused_lot in unused_lots:
            if not isinstance(unused_lot, UnusedLot):
                raise RP2TypeError(f"Parameter 'unused_lots' contains an element that is not an UnusedLot: {unused_lot}")
        self.__unused_lots: List[UnusedLot] = list(unused_lots)
        self.__all_account_2_balance: Dict[Account, RP2Decimal] = {
            Account.type_check("account", account): Configuration.type_check_decimal("balance", balance) for account, balance in account_2_balance.items()
        }
        self.__account_2_balance = {account: balance for account, balance in self.__all_account_2_balance.items() if balance > ZERO}
        if allocation_method is not None and not isinstance(allocation_method, AbstractAccountingMethod):
            raise RP2TypeError(f"Parameter 'allocation_method' is not of type AbstractAccountingMethod: {allocation_method}")
        self.__allocation_method = allocation_method
        self.__wallet_order: List[Account] = [Account.type_check("wallet_order", account) for account in wallet_order]
        self.__allocation_method_field = (
            Configuration.type_check_string("allocation_method_field", allocation_method_field) if allocation_method_field else None
        )
        self.__wallet_order_field = Configuration.type_check_string("wallet_order_field", wallet_order_field) if wallet_order_field else None

    # Returns the opening allocation, whose allocated lots are artificial InTransactions at the switch instant, one per (wallet, lot piece),
    # or None if no wallet holds units at the switch (there is nothing to allocate).
    def allocate(self) -> Optional[OpeningAllocation]:
        if not self.__account_2_balance:
            return None
        funded_account_2_balance = {account: self.__account_2_balance[account] for account in sorted(self.__account_2_balance, key=_account_sort_key)}
        # The country's policy chooses the rule, and its result is checked (see get_policy_allocation_rule()).
        rule = get_policy_allocation_rule(
            self.__country,
            self.__per_wallet_policy,
            self.__asset,
            self.__switch_timestamp,
            dict(funded_account_2_balance),
            self.__allocation_method,
            list(self.__wallet_order),
        )
        # Whatever rule the country chose, it must cover every wallet that holds units: otherwise some units would get no basis.
        missing_account_2_balance = {account: balance for account, balance in funded_account_2_balance.items() if account not in rule.wallet_order}
        if missing_account_2_balance:
            raise RP2ValueError(
                f"Wallets holding {self.__asset} funds at the per-wallet switch are missing from 'unused_basis_allocation_wallet_order': "
                f"{describe_balances(missing_account_2_balance)}"
            )
        # Wallets in the order that hold no funds at the switch get nothing.
        wallet_order: List[Account] = [account for account in rule.wallet_order if account in self.__account_2_balance]
        per_wallet_method = get_policy_accounting_method(self.__country, self.__per_wallet_policy, rule.allocation_method)

        def unused_lot_sort_key(unused_lot: UnusedLot) -> LotSortKey:
            return per_wallet_method.sort_key(unused_lot.acquired_lot)

        sorted_unused_lots = sorted(self.__unused_lots, key=unused_lot_sort_key)
        allocated_lots = self._fill_wallets(wallet_order, sorted_unused_lots)
        self._check_allocated_basis(sorted_unused_lots, allocated_lots)
        LOGGER.info(
            "%s: unused basis allocation at %s: allocated %d lot pieces to %d wallets",
            self.__asset,
            self.__switch_timestamp,
            len(allocated_lots),
            len(wallet_order),
        )
        return OpeningAllocation(
            asset=self.__asset,
            switch_timestamp=self.__switch_timestamp,
            is_automatic=rule.is_automatic,
            allocation_method_name=rule.allocation_method.name,
            # The configured order is the one that was applied (wallets in it that hold nothing get nothing). An automatic allocation doesn't
            # use it: its order is the one the country chose (e.g. in the US, the only wallet that holds units).
            wallet_order=wallet_order if rule.is_automatic else self.__wallet_order,
            account_2_balance=self.__all_account_2_balance,
            unused_lots=sorted_unused_lots,
            allocated_lots=allocated_lots,
            allocation_method_field=self.__allocation_method_field if self.__allocation_method is not None else None,
            wallet_order_field=None if rule.is_automatic else self.__wallet_order_field,
        )

    # Walks the wallets (in order) and the sorted lots together, like merging two queues: each step moves as much as possible of the current
    # lot into the current wallet, then advances whichever of the two is used up (a lot can be split across wallets and a wallet can receive
    # several lots). Units are compared with RP2Decimal's precision (13 decimals), like the check of the total units at the switch (see
    # tax_engine._check_balances_match_unused_lots()): a remainder of a lot smaller than that goes with the piece just taken from the lot, so
    # that every unused unit, and its basis, is allocated. Example: a wallet that holds 4.99999999999997 coins and an unused lot of 5 coins
    # (amounts with more than 13 decimals can differ that little): the wallet gets the 5 coins, which are the same at RP2's precision. Lots
    # that run out before every wallet is full, or units that are left when every wallet is full, stop the computation (see
    # _raise_lots_run_out() and _raise_units_left()).
    def _fill_wallets(self, wallet_order: List[Account], sorted_unused_lots: List[UnusedLot]) -> List[InTransaction]:
        result: List[InTransaction] = []
        lot_index = 0
        lot_amount_left = sorted_unused_lots[0].amount if sorted_unused_lots else ZERO
        for wallet_index, account in enumerate(wallet_order):
            balance_left = self.__account_2_balance[account]
            while balance_left > ZERO:
                if lot_index >= len(sorted_unused_lots):
                    self._raise_lots_run_out(wallet_order, sorted_unused_lots, wallet_index, balance_left)
                piece_amount = min(balance_left, lot_amount_left)
                if lot_amount_left - piece_amount == ZERO:
                    piece_amount = lot_amount_left
                result.append(self._create_allocated_lot(sorted_unused_lots[lot_index].acquired_lot, account, piece_amount))
                balance_left -= piece_amount
                lot_amount_left -= piece_amount
                if lot_amount_left == ZERO:
                    lot_index += 1
                    lot_amount_left = sorted_unused_lots[lot_index].amount if lot_index < len(sorted_unused_lots) else ZERO
        if lot_index < len(sorted_unused_lots):
            # What is left of the current lot, and the following lots.
            units_left = [UnusedLot(sorted_unused_lots[lot_index].acquired_lot, lot_amount_left), *sorted_unused_lots[lot_index + 1 :]]
            self._raise_units_left(wallet_order, sorted_unused_lots, units_left)
        return result

    # Every wallet is full, but the unused lots still have units (units_left: the remainder of a lot and the lots after it): they would be left
    # out of the allocation, with their basis. The check of the totals at the switch (see tax_engine._check_balances_match_unused_lots()) doesn't
    # prevent it when the input has amounts with more than 13 decimals, which only the Python API accepts (the input parser reads 11): a wallet
    # counts as full when what it still needs is zero at RP2's precision, and the parts that are never filled can add up to more than that.
    # Example: 8 wallets hold 1.00000000000004 coins each, and the unused lots are 8 lots of 1 coin plus 1 lot of 0.00000000000032 coins,
    # bought last. The totals match (8.00000000000032 coins), but each wallet gets a lot of 1 coin and is full, because it still needs only
    # 0.00000000000004 coins: the lot of 0.00000000000032 coins is left for no wallet. Before (C07 of the third review of eprbell/rp2#155), its
    # units and basis were left out without a message, or, with a basis of 0.0000000000001 or more, the basis check stopped with an internal
    # error (see _check_allocated_basis()). Now it's an input error, with the explanation of _get_precision_explanation().
    def _raise_units_left(self, wallet_order: List[Account], sorted_unused_lots: List[UnusedLot], units_left: List[UnusedLot]) -> NoReturn:
        amount = RP2Decimal(sum((unused_lot.amount for unused_lot in units_left), ZERO))
        cost_basis = RP2Decimal(sum((unused_lot.cost_basis for unused_lot in units_left), ZERO))
        explanation = self._get_precision_explanation(
            wallet_order,
            sorted_unused_lots,
            f"A wallet counts as full when what it still needs is zero at {CRYPTO_DECIMALS} decimals, and the parts that are never filled add up to "
            "the units left",
        )
        raise RP2ValueError(
            f"{self.__asset}: at the switch to per-wallet application ({self.__switch_timestamp}), {amount.normalize():f} {self.__asset} of the "
            f"unused lots, with a cost basis of {cost_basis.normalize():f}, are left after every wallet is full{explanation}"
        )

    # The opposite of _raise_units_left(): the unused lots run out before every wallet is full. The wallet at wallet_index still needs
    # balance_left, and the wallets after it in the order need all they hold: these units would get no lot, and no basis. The check of the
    # totals at the switch doesn't prevent it either when the input has amounts with more than 13 decimals: when what is left of a lot is zero
    # at RP2's precision, it goes to the wallet that takes the rest of the lot (see _fill_wallets()), and these parts can add up to more than
    # that. Example: 8 lots of 1.00000000000004 coins, 7 wallets that hold 1 coin each and 1 wallet, last in the order, that holds
    # 1.00000000000032 coins. The totals match (8.00000000000032 coins), but each of the 7 wallets takes a whole lot, 0.00000000000004 coins
    # more than it holds, and the last wallet gets the last lot and still needs 0.00000000000028 coins. The error shows these units and the
    # first wallet left short, with the explanation of _get_precision_explanation(). Before, it said only "Unused lots are insufficient to
    # cover the balance of Kraken/Alice at 2025-01-01 00:00:00+00:00", although the totals matched.
    def _raise_lots_run_out(self, wallet_order: List[Account], sorted_unused_lots: List[UnusedLot], wallet_index: int, balance_left: RP2Decimal) -> NoReturn:
        amount = balance_left + RP2Decimal(sum((self.__account_2_balance[account] for account in wallet_order[wallet_index + 1 :]), ZERO))
        explanation = self._get_precision_explanation(
            wallet_order,
            sorted_unused_lots,
            f"When what is left of a lot is zero at {CRYPTO_DECIMALS} decimals, it goes to the wallet that takes the rest of the lot, and these "
            "parts add up to the units that get no lot",
        )
        raise RP2ValueError(
            f"{self.__asset}: at the switch to per-wallet application ({self.__switch_timestamp}), the unused lots run out before every wallet is "
            f"full, and {amount.normalize():f} {self.__asset} that the wallets hold, starting with {_account_sort_key(wallet_order[wallet_index])}, "
            f"get no lot{explanation}"
        )

    # The explanation of an allocation error caused by amounts with more than 13 decimals (see _raise_units_left() and _raise_lots_run_out()):
    # an example of such an amount, a wallet balance or else an unused amount (e.g. "BlockFi/Bob holds 1.00000000000004 B1"), how it causes the
    # error (mechanism) and how to fix the input. Empty if there's no such amount: then the allocator was called with wallet balances that don't
    # match the unused lots, which the check of the totals at the switch prevents (see tax_engine._check_balances_match_unused_lots()).
    def _get_precision_explanation(self, wallet_order: List[Account], sorted_unused_lots: List[UnusedLot], mechanism: str) -> str:
        examples = [
            f"{_account_sort_key(account)} holds {self.__account_2_balance[account].normalize():f} {self.__asset}"
            for account in wallet_order
            if _has_more_decimals_than_rp2(self.__account_2_balance[account])
        ] + [
            f"{unused_lot.amount.normalize():f} {self.__asset} of lot {unused_lot.acquired_lot.get_name()} are unused"
            for unused_lot in sorted_unused_lots
            if _has_more_decimals_than_rp2(unused_lot.amount)
        ]
        if not examples:
            return ""
        return (
            f": the input has amounts with more than {CRYPTO_DECIMALS} decimals, which RP2 doesn't support (e.g. {examples[0]}). {mechanism}. Round "
            f"the amounts of the input to {CRYPTO_DECIMALS} decimals"
        )

    # The allocated lot pieces must have the cost basis of the unused lots, at RP2's precision (13 decimals), like their units (see
    # tax_engine._check_balances_match_unused_lots()): matching units don't prove that the basis matches. Each piece gets its share of the
    # cost basis of its lot (see InTransaction.create_derived_lot()), so a mismatch is a bug: before R19 a piece of a lot with a stated
    # total got its share of fiat_in_no_fee + fiat_fee instead. Example: 1 coin bought at $100 plus a $1 fee, with a stated total of $105,
    # has $105 of unused basis, but its piece got $101.
    def _check_allocated_basis(self, unused_lots: List[UnusedLot], allocated_lots: List[InTransaction]) -> None:
        unused_cost_basis = RP2Decimal(sum((unused_lot.cost_basis for unused_lot in unused_lots), ZERO))
        allocated_cost_basis = RP2Decimal(sum((lot.fiat_in_with_fee for lot in allocated_lots), ZERO))
        if allocated_cost_basis != unused_cost_basis:
            units = RP2Decimal(sum((lot.crypto_in for lot in allocated_lots), ZERO))
            raise RP2RuntimeError(
                f"Internal error: {self.__asset}: the lot pieces allocated at the switch to per-wallet application ({self.__switch_timestamp}) "
                f"have a cost basis of {allocated_cost_basis.normalize():f}, but the unused lots have {unused_cost_basis.normalize():f} (their "
                f"units match: {units.normalize():f})"
            )

    # Creates the artificial InTransaction that holds a piece of an unused lot in a wallet: a derived lot (see
    # InTransaction.create_derived_lot()) with the same per-unit basis (purchase fees included) and acquisition date as the original lot,
    # and the switch instant as timestamp.
    def _create_allocated_lot(self, acquired_lot: InTransaction, account: Account, amount: RP2Decimal) -> InTransaction:
        return InTransaction.create_derived_lot(
            source_lot=acquired_lot,
            amount=amount,
            timestamp=self.__switch_timestamp,
            account=account,
            origin=acquired_lot,
            notes=(
                f"Artificial transaction modeling the allocation of {amount} {acquired_lot.asset} of unused basis to "
                f"{account.exchange}/{account.holder} at the switch to per-wallet application ({self.__switch_timestamp})."
            ),
        )


# Accounts are displayed and sorted as <exchange>/<holder>, the same format used in the configuration file.
def _account_sort_key(account: Account) -> str:
    return f"{account.exchange}/{account.holder}"


# Whether an amount has more decimals than RP2's precision (13): e.g. 1.00000000000004 has 14. RP2Decimal compares values rounded to 13
# decimals, so the comparison is between plain decimals.
def _has_more_decimals_than_rp2(amount: RP2Decimal) -> bool:
    exact_amount = Decimal(amount)
    return exact_amount != exact_amount.quantize(CRYPTO_DECIMAL_MASK)
