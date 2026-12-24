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

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Callable, Dict, Iterator, List, Optional

from prezzemolo.utility import to_string

from rp2.abstract_entry import AbstractEntry
from rp2.account import Account
from rp2.configuration import Configuration
from rp2.in_transaction import InTransaction
from rp2.input_data import InputData
from rp2.intra_transaction import IntraTransaction
from rp2.logger import LOGGER
from rp2.out_transaction import OutTransaction
from rp2.rp2_decimal import ZERO, RP2Decimal
from rp2.rp2_error import RP2TypeError, RP2ValueError

# The 10-decimal precision that balances used before: RP2 no longer uses it, and keeps it for programs that import it (RP2 1.7.2 had it).
# Balances now use RP2Decimal's precision (13 decimals), like the lots (see BalanceSet).
CRYPTO_BALANCE_DECIMAL_MASK: Decimal = Decimal("1." + "0" * 10)


@dataclass(frozen=True, eq=True)
class Balance:
    configuration: Configuration
    asset: str
    exchange: str
    holder: str
    final_balance: RP2Decimal
    acquired_balance: RP2Decimal
    sent_balance: RP2Decimal
    received_balance: RP2Decimal

    def __post_init__(self) -> None:
        Configuration.type_check("configuration", self.configuration)
        self.configuration.type_check_asset("asset", self.asset)
        self.configuration.type_check_exchange("exchange", self.exchange)
        self.configuration.type_check_holder("holder", self.holder)
        self.configuration.type_check_decimal("final_balance", self.final_balance)
        self.configuration.type_check_decimal("acquired_balance", self.acquired_balance)
        self.configuration.type_check_decimal("sent_balance", self.sent_balance)
        self.configuration.type_check_decimal("received_balance", self.received_balance)

    def to_string(self, indent: int = 0, repr_format: bool = True, extra_data: Optional[List[str]] = None) -> str:
        class_specific_data: List[str] = []
        stringify: Callable[[object], str] = repr
        if not repr_format:
            stringify = str

        if repr_format:
            class_specific_data.append(f"{type(self).__name__}(asset={repr(self.asset)}")
        else:
            class_specific_data.append(f"{type(self).__name__}:")
            class_specific_data.append(f"asset={str(self.asset)}")

        class_specific_data.append(f"exchange={stringify(self.exchange)}")
        class_specific_data.append(f"holder={stringify(self.holder)}")
        class_specific_data.append(f"final_balance={self.final_balance:.8f}")
        class_specific_data.append(f"acquired_balance={self.acquired_balance:.8f}")
        class_specific_data.append(f"sent_balance={self.sent_balance:.8f}")
        class_specific_data.append(f"received_balance={self.received_balance:.8f}")

        if extra_data:
            class_specific_data.extend(extra_data)

        return to_string(indent=indent, repr_format=repr_format, data=class_specific_data)

    def __str__(self) -> str:
        return self.to_string(indent=0, repr_format=False)

    def __repr__(self) -> str:
        return self.to_string(indent=0, repr_format=True)


class BalanceSet:
    @classmethod
    def type_check(cls, name: str, instance: "BalanceSet") -> "BalanceSet":
        Configuration.type_check_parameter_name(name)
        if not isinstance(instance, cls):
            raise RP2TypeError(f"Parameter '{name}' is not of type {cls.__name__}: {instance}")
        return instance

    # from_date is not used when computing average price per unit: only to_date is relevant.
    def __init__(
        self,
        configuration: Configuration,
        input_data: InputData,
        to_date: date,
    ) -> None:
        Configuration.type_check("configuration", configuration)
        self.__input_data = InputData.type_check("input_data", input_data)

        self.__asset: str = configuration.type_check_asset("in_transaction_set.asset", input_data.asset)
        self._balances: List[Balance] = []

        acquired_balances: Dict[Account, RP2Decimal] = {}
        sent_balances: Dict[Account, RP2Decimal] = {}
        received_balances: Dict[Account, RP2Decimal] = {}
        final_balances: Dict[Account, RP2Decimal] = {}

        from_account: Account
        to_account: Account

        # A wallet can't send or sell more than it holds (unless -n allows negative balances). The balances are compared with RP2Decimal's
        # precision (13 decimals), like the lots of the gain/loss computation, in every year: e.g. a wallet that holds 1 coin and sends
        # 1.00000000004 goes negative, and the transfer is reported here. Before, balances used 10 decimals and accepted such a transfer
        # before the switch to per-wallet application: then the units of the wallets and of the lots differed at the switch.
        # Balances for bought and earned currency
        for transaction in get_balance_order(self.__input_data):
            if transaction.tax_date > to_date:
                break
            if isinstance(transaction, InTransaction):
                in_transaction: InTransaction = transaction
                to_account = Account(in_transaction.exchange, in_transaction.holder)
                acquired_balances[to_account] = acquired_balances.get(to_account, ZERO) + in_transaction.crypto_in
                final_balances[to_account] = final_balances.get(to_account, ZERO) + in_transaction.crypto_in

            # Balances for currency that is moved across accounts
            if isinstance(transaction, IntraTransaction):
                intra_transaction: IntraTransaction = transaction
                from_account = Account(intra_transaction.from_exchange, intra_transaction.from_holder)
                to_account = Account(intra_transaction.to_exchange, intra_transaction.to_holder)
                sent_balances[from_account] = sent_balances.get(from_account, ZERO) + intra_transaction.crypto_sent
                received_balances[to_account] = received_balances.get(to_account, ZERO) + intra_transaction.crypto_received
                # The sending wallet must hold what it sends, also when it sends to itself (the same exchange and holder): so its balance is
                # checked before the received units arrive. Example: a wallet that holds 1 coin and sends 5 to itself with a fee of 0.01 (it
                # receives 4.99) goes negative (-4), like a transfer of 5 to another wallet. Before (C05 of the third review of
                # eprbell/rp2#155), only the net change of a transfer to the same wallet (-0.01) was checked: universal application accepted
                # it and disposed of the fee, while per-wallet application rejected it, because the wallet's lots don't have the 5 coins.
                final_balances[from_account] = final_balances.get(from_account, ZERO) - intra_transaction.crypto_sent
                if final_balances[from_account] < ZERO and not configuration.allow_negative_balances:
                    same_wallet_note = (
                        f" (a transfer to the same wallet, which must hold the {intra_transaction.crypto_sent.normalize():f} {intra_transaction.asset} "
                        f"it sends, although it receives {intra_transaction.crypto_received.normalize():f} back)"
                        if from_account == to_account
                        else ""
                    )
                    raise RP2ValueError(
                        f'{intra_transaction.asset} balance of account "{from_account.exchange}" (holder "{from_account.holder}") went negative '
                        f"({final_balances[from_account]}) on the following transaction{same_wallet_note}: {intra_transaction}"
                    )
                final_balances[to_account] = final_balances.get(to_account, ZERO) + intra_transaction.crypto_received

            # Balances for sold and gifted currency. The units that leave the wallet are crypto_out_with_fee, the amount that the gain/loss
            # computation takes from the lots: the input can state it, also when it differs from crypto_out_no_fee + crypto_fee (with a
            # warning), and then both must use the same amount. Example: a sale of 1 unit with a fee of 0.01 and a stated
            # crypto_out_with_fee of 1.01000001 takes 1.01000001 units from the lots and from the balance.
            if isinstance(transaction, OutTransaction):
                out_transaction: OutTransaction = transaction
                from_account = Account(out_transaction.exchange, out_transaction.holder)
                sent_balances[from_account] = sent_balances.get(from_account, ZERO) + out_transaction.crypto_out_with_fee
                final_balances[from_account] = final_balances.get(from_account, ZERO) - out_transaction.crypto_out_with_fee
                if final_balances[from_account] < ZERO and not configuration.allow_negative_balances:
                    raise RP2ValueError(
                        f'{out_transaction.asset} balance of account "{from_account.exchange}" (holder "{from_account.holder}") went negative '
                        f"({final_balances[from_account]}) on the following transaction: {out_transaction}"
                    )

        for account, final_balance in final_balances.items():
            balance = Balance(
                configuration,
                self.__asset,
                account.exchange,
                account.holder,
                final_balance,
                acquired_balances.get(account, ZERO),
                sent_balances.get(account, ZERO),
                received_balances.get(account, ZERO),
            )
            LOGGER.debug("created balance: %s", balance)
            self._balances.append(balance)

        self._balances.sort(key=_balance_sort_key)

    def __str__(self) -> str:
        output: List[str] = []
        output.append(f"{type(self).__name__}:")
        output.append(f"  asset={self.asset}")
        output.append("  balances=")
        for balance in self:
            output.append(f"{balance.to_string(indent=2, repr_format=False)}")
        return "\n".join(output)

    def __repr__(self) -> str:
        output: List[str] = []
        output.append(f"{type(self).__name__}(")
        output.append(f", asset={repr(self.asset)}")
        output.append(", balances=[")
        count: int = 0
        for balance in self:
            if count > 0:
                output.append(", ")
            output.append(repr(balance))
            count += 1
        output.append("]")
        output.append(")")
        return "".join(output)

    def __iter__(self) -> "BalanceSetIterator":
        return BalanceSetIterator(self)

    @property
    def count(self) -> int:
        return len(self._balances)

    @property
    def asset(self) -> str:
        return self.__asset


# Like EntrySetIterator, it derives from Iterator, which adds the __iter__() method that the iterator protocol requires: without it,
# comprehensions over a BalanceSet (e.g. [b for b in balance_set]) fail on Python 3.13+ with "'BalanceSetIterator' object is not iterable".
class BalanceSetIterator(Iterator[Balance]):
    def __init__(self, balance_set: BalanceSet) -> None:
        self.__balance_set: BalanceSet = balance_set
        self.__balance_set_size: int = len(self.__balance_set._balances)
        self.__index: int = 0

    def __next__(self) -> Balance:
        result: Optional[Balance] = None
        if self.__index < self.__balance_set_size:
            result = self.__balance_set._balances[self.__index]  # pylint: disable=protected-access
            self.__index += 1
            return result
        raise StopIteration(self)


def _balance_sort_key(balance: Balance) -> str:
    return f"{balance.exchange}_{balance.holder}"


def _transaction_time_sort_key(transaction: AbstractEntry) -> datetime:
    return transaction.timestamp


# The transactions in the order in which they change the balances of the wallets: by time and, at the same instant, in-transactions, then
# transfers, then out-transactions, each group in the order of its table (Python's sort is stable). Example: a wallet can sell a coin at the
# instant at which it receives it.
def get_balance_order(input_data: InputData) -> List[AbstractEntry]:
    transactions: List[AbstractEntry] = [
        *input_data.unfiltered_in_transaction_set,
        *input_data.unfiltered_intra_transaction_set,
        *input_data.unfiltered_out_transaction_set,
    ]
    return sorted(transactions, key=_transaction_time_sort_key)
