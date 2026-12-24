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

# The input parser reads amounts with 11 decimals (see ods_parser.py), so the amounts of a wallet that the spreadsheet empties may not add up
# to zero. Example (ETH): Kraken gets 0.1234567890136 and 0.2345678901236, then sends everything, 0.3580246791372. With 11 decimals it gets
# 0.12345678901 + 0.23456789012 = 0.35802467913 and sends 0.35802467914: 0.00000000001 more than it holds. When the rounding goes the other
# way, 0.00000000001 stay in the wallet. Without a correction, RP2 would refuse this input ("went negative"), and at the switch to per-wallet
# application the wallet of the second case would still hold units, so that RP2 could ask for an allocation rule that isn't needed.
#
# So the transaction that empties a wallet takes what the wallet holds: in the example, the transfer is read as 0.35802467913. RP2 follows the
# balance of each wallet with the amounts of the cells and with the rounded ones, and corrects the rounding of a transfer or an
# out-transaction only if:
# - the cells empty the wallet, and the rounded amounts don't (they leave something, or take too much); or
# - the rounded amounts take more than the wallet holds, and the cells don't.
# If the cells themselves take more than the wallet holds, nothing is corrected and RP2 stops with an error (see BalanceSet): e.g. a wallet
# that holds 1 coin and sends 1.00000000004. An amount of up to 11 decimals is read as it is, so a wallet with such amounts needs no
# correction, unless they are large: from 65,536 units, a floating point number (what a cell holds) isn't precise to 11 decimals, e.g. RP2
# reads 1234567.123456 as 1234567.12345599988.

from collections import defaultdict
from decimal import Decimal
from typing import DefaultDict, Dict, Mapping, NamedTuple, cast

from rp2.abstract_transaction import AbstractTransaction
from rp2.account import Account
from rp2.balance import get_balance_order
from rp2.entry_types import TransactionType
from rp2.in_transaction import InTransaction
from rp2.input_data import InputData
from rp2.intra_transaction import IntraTransaction
from rp2.out_transaction import OutTransaction
from rp2.rp2_decimal import ZERO, RP2Decimal

# The decimals of the amounts that the parser reads: enough for a thousandth of a satoshi (0.00000000001 BTC).
INPUT_DECIMALS: int = 11
_INPUT_UNIT: Decimal = Decimal(1).scaleb(-INPUT_DECIMALS)
# The significant digits of a number that every spreadsheet program keeps in a cell: e.g. LibreOffice saves 12345.678901234567 as
# 12345.6789012346.
_CELL_DIGITS: int = 15


# The units that a transaction takes from its wallet and those that it adds to a wallet (the destination, for a transfer), as the cells have
# them. Example: a transfer of 1 coin with a fee of 0.1 takes 1 and adds 0.9.
class CellUnits(NamedTuple):
    taken: Decimal
    added: Decimal


# How much more (or less, if negative) a transaction takes and adds after the correction of its rounding.
class UnitCorrection(NamedTuple):
    taken: RP2Decimal
    added: RP2Decimal


# The largest difference between an amount and its cell: half a unit of the 15th digit. Example: 0.00000000005 for 12345.6789012346.
def _get_cell_error(cell_amount: Decimal) -> Decimal:
    return Decimal(5).scaleb(cell_amount.adjusted() - _CELL_DIGITS)


# The balance of a wallet, with the rounded amounts, which RP2 uses, and with the amounts of the cells.
class _WalletBalance:
    def __init__(self) -> None:
        self.__rounded: RP2Decimal = ZERO
        self.__cells: Decimal = Decimal(0)
        self.__cell_error: Decimal = Decimal(0)

    def add(self, rounded_units: RP2Decimal, cell_units: Decimal) -> None:
        self.__rounded += rounded_units
        self.__cells += cell_units
        self.__cell_error += _get_cell_error(cell_units)

    # How much more (or less, if negative) a transaction must take from the wallet than rounded_units, its rounded amount (see the rules at
    # the top). The cells empty the wallet if what they leave is less than RP2 can read (half of the last decimal) or than the cells can
    # show, in a large balance.
    def get_correction(self, rounded_units: RP2Decimal, cell_units: Decimal) -> RP2Decimal:
        rounded_left: RP2Decimal = self.__rounded - rounded_units
        cells_left: Decimal = self.__cells - cell_units
        if abs(cells_left) <= max(_INPUT_UNIT / 2, self.__cell_error + _get_cell_error(cell_units)):
            return rounded_left
        if rounded_left < ZERO and cells_left > 0:
            return rounded_left - RP2Decimal(cells_left.quantize(_INPUT_UNIT))
        return ZERO


# The transactions of the input data whose rounding must be corrected (see the rules at the top), given the units that their cells have.
def get_unit_corrections(input_data: InputData, transaction_2_cell_units: Mapping[AbstractTransaction, CellUnits]) -> Dict[AbstractTransaction, UnitCorrection]:
    result: Dict[AbstractTransaction, UnitCorrection] = {}
    wallet_2_balance: DefaultDict[Account, _WalletBalance] = defaultdict(_WalletBalance)
    wallet: _WalletBalance
    change: RP2Decimal
    for entry in get_balance_order(input_data):
        transaction: AbstractTransaction = cast(AbstractTransaction, entry)
        cell_units: CellUnits = transaction_2_cell_units[transaction]
        if isinstance(transaction, InTransaction):
            wallet_2_balance[Account(transaction.exchange, transaction.holder)].add(transaction.crypto_in, cell_units.added)
        elif isinstance(transaction, IntraTransaction):
            wallet = wallet_2_balance[Account(transaction.from_exchange, transaction.from_holder)]
            # The units that arrive change like the units sent, so that the fee stays the same. If nothing arrives, only the units sent change.
            smallest_amount: RP2Decimal = transaction.crypto_received if transaction.crypto_received > ZERO else transaction.crypto_sent
            change = _limit_correction(wallet.get_correction(transaction.crypto_sent, cell_units.taken), smallest_amount)
            received_change: RP2Decimal = change if transaction.crypto_received > ZERO else ZERO
            if change != ZERO:
                result[transaction] = UnitCorrection(taken=change, added=received_change)
            wallet.add(ZERO - transaction.crypto_sent - change, -cell_units.taken)
            wallet_2_balance[Account(transaction.to_exchange, transaction.to_holder)].add(transaction.crypto_received + received_change, cell_units.added)
        elif isinstance(transaction, OutTransaction):
            wallet = wallet_2_balance[Account(transaction.exchange, transaction.holder)]
            is_fee: bool = transaction.transaction_type == TransactionType.FEE
            change = _limit_correction(
                wallet.get_correction(transaction.crypto_out_with_fee, cell_units.taken), transaction.crypto_fee if is_fee else transaction.crypto_out_no_fee
            )
            if change != ZERO:
                result[transaction] = UnitCorrection(taken=change, added=ZERO)
            wallet.add(ZERO - transaction.crypto_out_with_fee - change, -cell_units.taken)
    return result


# The correction, or zero if it's as large as the amount that it corrects, which must stay above zero: then the transaction stays as it is.
def _limit_correction(correction: RP2Decimal, amount: RP2Decimal) -> RP2Decimal:
    return correction if amount + correction > ZERO else ZERO
