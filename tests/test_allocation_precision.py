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

# R34 of the second review of eprbell/rp2#155: at the switch to per-wallet application, the units of the wallets and of the unused lots are
# compared with one precision, RP2Decimal's 13 decimals, the precision of the gain/loss computation and of the allocation. Before, the check
# of the totals used 10 decimals and the allocation 13, so a difference between the two passed the check and then:
# - failed the allocation, with more units in the wallets than in the lots ("Unused lots are insufficient to cover the balance of ...");
# - or silently left units and basis unallocated, with fewer.
# Now such a difference stops the computation at the check, with the difference in the error, and a remainder of a lot below the precision
# is allocated with the last piece of the lot. C07 of the third review: units of the unused lots that are left when every wallet is full stop
# the computation too (see test_units_left_after_every_wallet_is_full()), and lots that run out before every wallet is full stop it with an
# error that says why (see test_lots_run_out_before_every_wallet_is_full()). The examples need amounts with more than 13 decimals, which only
# the Python API accepts (the input parser reads 11): RP2 doesn't support more than its 13 decimals, and these tests check that it stops
# clearly when they matter.

import re
import unittest
from decimal import Decimal
from typing import List, Optional

from per_wallet_common import _COINBASE, _UTC, AbstractPerWalletTest, _allocation_config, _create_configuration, _In, _Intra, _Out

from rp2.account import Account
from rp2.computed_data import ComputedData
from rp2.per_wallet_configuration import PerWalletConfiguration
from rp2.rp2_decimal import RP2Decimal
from rp2.rp2_error import RP2ValueError
from rp2.tax_engine import compute_tax_per_wallet

# A purchase in 2025, so that the computation reaches the switch.
_PURCHASE_AFTER_THE_SWITCH: _In = _In("i99", "2025-02-01T00:00:00+00:00", "Coinbase", "Buy", "100", "1")

# The 8 wallets of the test configuration, in the order in which the tests of the units at the switch fill them.
_WALLETS = tuple(Account(exchange, holder) for exchange in ("BlockFi", "Coinbase", "Coinbase Pro", "Kraken") for holder in ("Bob", "Alice"))


# 8 lots bought on Coinbase/Bob in January 2024 for $100 per coin (i1 to i8), and transfers in February 2024 from Coinbase/Bob to the other
# wallets of _WALLETS: each one gets wallet_amount, and the last one (Kraken/Alice) last_wallet_amount if given. Coinbase/Bob keeps the rest.
def _lots_and_transfers(lot_amount: str, wallet_amount: str, last_wallet_amount: Optional[str] = None) -> List[object]:
    result: List[object] = [_In(f"i{day}", f"2024-01-0{day}T00:00:00+00:00", "Coinbase", "Buy", "100", lot_amount) for day in range(1, 9)]
    for day, wallet in enumerate((wallet for wallet in _WALLETS if wallet != _COINBASE), start=1):
        amount = last_wallet_amount if last_wallet_amount and wallet == _WALLETS[-1] else wallet_amount
        result.append(_Intra(f"t{day}", f"2024-02-0{day}T00:00:00+00:00", "Coinbase", wallet.exchange, "100", amount, amount, to_holder=wallet.holder))
    return result


# The exact value of a decimal: RP2Decimal compares values rounded to 13 decimals.
def _exact(value: RP2Decimal) -> Decimal:
    return Decimal(value)


class TestAllocationPrecision(AbstractPerWalletTest):
    def _compute(self, transactions: List[object], per_wallet_configuration: Optional[PerWalletConfiguration] = _UTC) -> ComputedData:
        configuration = _create_configuration(per_wallet_configuration)
        return compute_tax_per_wallet(configuration, self._create_accounting_engine(None), self._create_input_data(configuration, transactions))

    # The examples of the review, with 10 lots of 1 coin bought in 2024 for $100 each:
    # - 10 sales of 0.99999999999996 coins: each takes its lot whole (it needs all of it, at 13 decimals), but the wallet keeps
    #   0.00000000000004 coins of each, 0.0000000000004 in total, which no unused lot has. Before, the check passed and the allocation
    #   failed with "Unused lots are insufficient to cover the balance of Coinbase/Bob";
    # - with a lot of 5 coins too, 10 sales of 1.00000000000004 coins: each takes its lot whole and 0.00000000000004 coins more (at 13
    #   decimals, the lot covers it), so the wallet keeps 4.9999999999996 coins, while the lot of 5 coins is unused. Before, the check passed
    #   and the allocation silently left 0.0000000000004 coins of the lot, and $0.00000000004 of basis, unallocated.
    def test_difference_above_the_precision_stops_at_the_check(self) -> None:
        lots: List[object] = [_In(f"i{day}", f"2024-01-{day:02d}T00:00:00+00:00", "Coinbase", "Buy", "100", "1") for day in range(1, 11)]
        undershooting_sales: List[object] = [
            _Out(f"o{day}", f"2024-02-{day:02d}T00:00:00+00:00", "Coinbase", "200", "0.99999999999996") for day in range(1, 11)
        ]
        overshooting_sales: List[object] = [_Out(f"o{day}", f"2024-02-{day:02d}T00:00:00+00:00", "Coinbase", "200", "1.00000000000004") for day in range(1, 11)]
        five_coins: _In = _In("i11", "2024-01-20T00:00:00+00:00", "Coinbase", "Buy", "100", "5")
        for description, transactions, error in (
            (
                "wallet with more units",
                [*lots, *undershooting_sales, _PURCHASE_AFTER_THE_SWITCH],
                r"Total wallet balance \(4\.0E-13\) doesn't match unused lot amount \(0\) at the switch to per-wallet application: they differ by "
                r"4\.0E-13, more than RP2's precision \(13 decimals\)",
            ),
            (
                "wallet with fewer units",
                [*lots, five_coins, *overshooting_sales, _PURCHASE_AFTER_THE_SWITCH],
                r"Total wallet balance \(4\.99999999999960\) doesn't match unused lot amount \(5\) at the switch to per-wallet application: they "
                r"differ by -4\.0E-13, more than RP2's precision \(13 decimals\)",
            ),
        ):
            with self.subTest(description=description), self.assertRaisesRegex(RP2ValueError, error):
                self._compute(transactions)

    # A difference below the precision passes the check, and the allocation gives the wallet all the unused units and their basis. Example:
    # lots of 1 coin and of 5 coins, bought in 2024 for $100 each, and a sale of 1.00000000000003 coins, which takes the first lot whole and
    # 0.00000000000003 coins more: the wallet keeps 4.99999999999997 coins, and the unused lot has 5. The wallet gets the 5 coins and their
    # $500 of basis. Before, it got 4.99999999999997 coins, and 0.00000000000003 coins and $0.000000000003 of basis were left out.
    def test_remainder_below_the_precision_is_allocated(self) -> None:
        computed_data = self._compute(
            [
                _In("i1", "2024-01-01T00:00:00+00:00", "Coinbase", "Buy", "100", "1"),
                _In("i2", "2024-01-02T00:00:00+00:00", "Coinbase", "Buy", "100", "5"),
                _Out("o1", "2024-02-01T00:00:00+00:00", "Coinbase", "200", "1.00000000000003"),
                _PURCHASE_AFTER_THE_SWITCH,
            ]
        )
        allocation = computed_data.opening_allocation
        assert allocation is not None
        self.assertEqual(_exact(allocation.opening_balance), Decimal("4.99999999999997"))
        self.assertEqual(_exact(allocation.unused_crypto), Decimal("5"))
        self.assertEqual(_exact(allocation.allocated_crypto), Decimal("5"))
        self.assertEqual(_exact(allocation.allocated_cost_basis), _exact(allocation.unused_cost_basis))

    # C07 of the third review of eprbell/rp2#155: units of the unused lots can be left when every wallet is full, even though the totals match
    # at the switch, because a wallet counts as full when what it still needs is zero at 13 decimals. The review's example: 8 lots of 1 coin,
    # bought on Coinbase/Bob in January 2024 for $100 each, and a lot of 0.00000000000032 coins bought last, at $0.01 or $1 per coin. Transfers
    # of 1.00000000000004 coins leave as many in each of the 8 wallets of the test configuration. At the switch, each wallet gets a lot of 1
    # coin and is full, because it still needs only 0.00000000000004 coins, and the lot of 0.00000000000032 coins is left for no wallet.
    # Before:
    # - at $0.01, its units and its $0.0000000000000032 of basis were left out without a message;
    # - at $1, the basis check stopped with "Internal error: ... cost basis of 800, but the unused lots have 800.00000000000032".
    # Now both stop with an input error that names a wallet with more than 13 decimals. The same happens with 8 lots of 0.99999999999996
    # coins and transfers of 1 coin: each wallet gets a lot and still needs 0.00000000000004 coins. The error then names a lot, because no
    # wallet has more than 13 decimals (before, the basis check stopped with the internal error).
    def test_units_left_after_every_wallet_is_full(self) -> None:
        wallets_with_more_decimals = ("1", "1.00000000000004", "BlockFi/Bob holds 1.00000000000004 B1")
        lots_with_more_decimals = ("0.99999999999996", "1", "0.99999999999996 B1 of lot i1 are unused")
        # Each case: the amount of each of the 8 lots bought at $100 per coin, the amount that each wallet holds at the switch, the price of the
        # last lot, the cost basis that is left and the example of the error.
        for (lot_amount, wallet_amount, example), price, cost_basis_left in (
            (wallets_with_more_decimals, "0.01", "0.0000000000000032"),
            (wallets_with_more_decimals, "1", "0.00000000000032"),
            (lots_with_more_decimals, "1", "0.00000000000032"),
        ):
            last_lot = _In("i9", "2024-01-09T00:00:00+00:00", "Coinbase", "Buy", price, "0.00000000000032")
            transactions: List[object] = [*_lots_and_transfers(lot_amount, wallet_amount), last_lot, _PURCHASE_AFTER_THE_SWITCH]
            error = re.escape(
                "B1: at the switch to per-wallet application (2025-01-01 00:00:00+00:00), 0.00000000000032 B1 of the unused lots, with a cost "
                f"basis of {cost_basis_left}, are left after every wallet is full: the input has amounts with more than 13 decimals, which RP2 "
                f"doesn't support (e.g. {example}). A wallet counts as full when what it still needs is zero at 13 decimals, and the parts that "
                "are never filled add up to the units left. Round the amounts of the input to 13 decimals"
            )
            with self.subTest(example=example, price=price), self.assertRaisesRegex(RP2ValueError, f"{error}$"):
                self._compute(transactions, _allocation_config(_WALLETS))

    # The opposite: the unused lots run out before every wallet is full, even though the totals match at the switch, because when what is left
    # of a lot is zero at 13 decimals, it goes to the wallet that takes the rest of the lot. Two examples, with 8 lots bought on Coinbase/Bob
    # in January 2024 for $100 per coin, and transfers that leave the last wallet of the order, Kraken/Alice, with 0.00000000000028 coins more
    # than the lot it gets:
    # - lots of 1.00000000000004 coins, wallets of 1 coin, and Kraken/Alice with 1.00000000000032 coins;
    # - lots of 1 coin, wallets of 0.99999999999996 coins, and Kraken/Alice with 1.00000000000028 coins.
    # Each of the first 7 wallets takes a whole lot, 0.00000000000004 coins more than it holds, and Kraken/Alice gets the last lot and still
    # needs 0.00000000000028 coins. Before, the error didn't say how many units got no lot, nor why: "Unused lots are insufficient to cover
    # the balance of Kraken/Alice at 2025-01-01 00:00:00+00:00".
    def test_lots_run_out_before_every_wallet_is_full(self) -> None:
        # Each case: the amount of each lot, the amount that each wallet but Kraken/Alice holds at the switch, the amount that Kraken/Alice
        # holds and the example of the error.
        for lot_amount, wallet_amount, last_wallet_amount, example in (
            ("1.00000000000004", "1", "1.00000000000032", "Kraken/Alice holds 1.00000000000032 B1"),
            ("1", "0.99999999999996", "1.00000000000028", "BlockFi/Bob holds 0.99999999999996 B1"),
        ):
            transactions: List[object] = [*_lots_and_transfers(lot_amount, wallet_amount, last_wallet_amount), _PURCHASE_AFTER_THE_SWITCH]
            error = re.escape(
                "B1: at the switch to per-wallet application (2025-01-01 00:00:00+00:00), the unused lots run out before every wallet is full, and "
                "0.00000000000028 B1 that the wallets hold, starting with Kraken/Alice, get no lot: the input has amounts with more than 13 "
                f"decimals, which RP2 doesn't support (e.g. {example}). When what is left of a lot is zero at 13 decimals, it goes to the wallet "
                "that takes the rest of the lot, and these parts add up to the units that get no lot. Round the amounts of the input to 13 decimals"
            )
            with self.subTest(example=example), self.assertRaisesRegex(RP2ValueError, f"{error}$"):
                self._compute(transactions, _allocation_config(_WALLETS))


if __name__ == "__main__":
    unittest.main()
