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

from datetime import datetime
from typing import Callable, Dict, List, NamedTuple, Optional

from rp2.abstract_entry import AbstractEntry
from rp2.abstract_transaction import ENGLISH_NAME_TEXTS, AbstractTransaction, TransactionNameTexts
from rp2.account import Account
from rp2.configuration import Configuration
from rp2.entry_types import ExchangeLink, TransactionType, WithholdingPurpose
from rp2.logger import LOGGER
from rp2.rp2_decimal import FIAT_DECIMAL_MASK, ZERO, RP2Decimal
from rp2.rp2_error import RP2Error, RP2TypeError, RP2ValueError


# The link to the sale of an exchange and the withholding of a purchase, as read from its fields (see linked_exchange.py).
class _ExchangeFields(NamedTuple):
    exchange_link: Optional[ExchangeLink]
    withholding: Optional[WithholdingPurpose]


# The design guidelines give each field a read-only property: with the 3 per-wallet ones (originates_from, original_lot and
# cost_basis_timestamp, for the lots created by transfers) InTransaction has 23 public methods, more than pylint's default maximum of 20.
class InTransaction(AbstractTransaction):  # pylint: disable=too-many-public-methods
    @classmethod
    def type_check(cls, name: str, instance: AbstractEntry) -> "InTransaction":
        Configuration.type_check_parameter_name(name)
        if not isinstance(instance, cls):
            raise RP2TypeError(f"Parameter '{name}' is not of type {cls.__name__}: {instance}")
        return instance

    # Creates a derived lot: an artificial InTransaction with amount units of source_lot, in the wallet of account from timestamp on. The
    # transfers of per-wallet application (the units that arrive in the destination wallet, see TransferAnalyzer) and the allocation of
    # unused basis at the switch (see UnusedBasisAllocator) create their lots with it, so that every derived lot keeps for its units:
    # - the cost basis of source_lot: each fiat value (fiat_in_no_fee, fiat_fee and fiat_in_with_fee, which is the cost basis) is the value
    #   of source_lot times amount / source_lot.crypto_in, even if it's smaller than RP2Decimal's 13 decimals. Example: 0.4 units of a lot of
    #   1 unit bought for $100 plus a $1 fee cost $40 plus a $0.40 fee, $40.40 in total, and 0.000000001 units of a lot bought at $0.00001 per
    #   unit cost $0.00000000000001. fiat_in_with_fee is prorated too, rather than recomputed as fiat_in_no_fee + fiat_fee: the input can
    #   state a total that differs from that sum (with a warning), and universal application uses that total as cost basis. Example: 0.4
    #   units of a lot of 1 unit bought for $100, with a stated total of $101, cost $40.40;
    # - the acquisition date of the original lot (cost_basis_timestamp), which determines the holding period and the order of FIFO.
    # Its from_lot is source_lot, its origin is the transaction that creates it (the transfer that brings the units to the wallet, or source_lot
    # for the allocation at the switch), and its unique id is <unique id of origin>/<artificial id> (e.g. t1/-1). Errors name the wallet, the
    # instant, source_lot and the row of the input that it comes from (see _get_lot_description()).
    @classmethod
    def create_derived_lot(
        cls, source_lot: "InTransaction", amount: RP2Decimal, timestamp: datetime, account: Account, origin: AbstractTransaction, notes: str
    ) -> "InTransaction":
        cls.type_check("source_lot", source_lot)
        if not isinstance(timestamp, datetime):
            raise RP2TypeError(f"Parameter 'timestamp' is not of type datetime: {timestamp}")
        Account.type_check("account", account)
        AbstractTransaction.type_check("origin", origin)
        Configuration.type_check_string("notes", notes)
        configuration: Configuration = source_lot.configuration
        try:
            configuration.type_check_positive_decimal("amount", amount, non_zero=True)
            if amount > source_lot.crypto_in:
                raise RP2ValueError(f"Parameter 'amount' has value {amount}, more than the {source_lot.crypto_in} {source_lot.asset} of the lot")
            fraction: RP2Decimal = amount / source_lot.crypto_in
            artificial_id: int = configuration.get_new_artificial_id()
            return cls(
                configuration=configuration,
                timestamp=timestamp.isoformat(),
                asset=source_lot.asset,
                exchange=account.exchange,
                holder=account.holder,
                transaction_type=source_lot.transaction_type.value,
                spot_price=source_lot.spot_price,
                crypto_in=amount,
                fiat_in_no_fee=source_lot.fiat_in_no_fee * fraction,
                fiat_in_with_fee=source_lot.fiat_in_with_fee * fraction,
                fiat_fee=source_lot.fiat_fee * fraction,
                row=artificial_id,
                unique_id=f"{origin.unique_id}/{artificial_id}",
                notes=notes,
                from_lot=source_lot,
                cost_basis_timestamp=source_lot.cost_basis_timestamp.isoformat(),
                origin=origin,
            )
        except RP2Error as exc:
            raise type(exc)(
                f"{source_lot.asset}: cannot create a lot of {amount} {source_lot.asset} in {account.exchange}/{account.holder} at {timestamp} "
                f"from {_get_lot_description(source_lot)}: {exc.message}"
            ) from exc

    def __init__(
        self,
        configuration: Configuration,
        timestamp: str,
        asset: str,
        exchange: str,
        holder: str,
        transaction_type: str,
        spot_price: RP2Decimal,
        crypto_in: RP2Decimal,
        crypto_fee: Optional[RP2Decimal] = None,
        fiat_in_no_fee: Optional[RP2Decimal] = None,
        fiat_in_with_fee: Optional[RP2Decimal] = None,
        fiat_fee: Optional[RP2Decimal] = None,
        row: Optional[int] = None,
        unique_id: Optional[str] = None,
        notes: Optional[str] = None,
        from_lot: Optional["InTransaction"] = None,
        cost_basis_timestamp: Optional[str] = None,
        exchange_out_asset: Optional[str] = None,
        exchange_out_unique_id: Optional[str] = None,
        withholding: Optional[str] = None,
        origin: Optional[AbstractTransaction] = None,
    ) -> None:
        super().__init__(configuration, timestamp, asset, transaction_type, spot_price, row, unique_id, notes)

        self.__exchange: str = configuration.type_check_exchange("exchange", exchange)
        self.__holder: str = configuration.type_check_holder("holder", holder)
        # An in-transaction adds units, so crypto_in must be positive, for STAKING too. RP2 1.6.0 let a STAKING in-transaction have a
        # negative crypto_in, to record staking losses (#119), but the tax computation never supported it: it stopped later, with
        # "Parameter 'taxable_event_amount' has non-positive value". Now such a row stops RP2 when the input is read, with an error that names
        # its row and says how RP2 records a staking loss: as an out-transaction of type STAKING. Example: if the protocol takes 0.5 coins
        # away from a node, the input has an OUT row of type STAKING with crypto_out_no_fee 0.5, not an IN row of type STAKING with crypto_in
        # -0.5. A STAKING row with zero crypto_in stops with the same error.
        self.__crypto_in: RP2Decimal = configuration.type_check_decimal("crypto_in", crypto_in)
        if self.transaction_type == TransactionType.STAKING and self.__crypto_in <= ZERO:
            unique_id_text: str = f" (unique id {self.unique_id})" if self.unique_id else ""
            raise RP2ValueError(
                f"{self.asset} {type(self).__name__} ({self.timestamp}, id {self.internal_id}): the STAKING in-transaction in row {self.row} of "
                f"the {self.asset} input sheet{unique_id_text} has crypto_in {self.__crypto_in.normalize():f}, which is not supported: an "
                "in-transaction must add units. Record a staking loss as an out-transaction of type STAKING"
            )
        configuration.type_check_positive_decimal("crypto_in", self.__crypto_in, non_zero=True)
        self.__crypto_fee: RP2Decimal = configuration.type_check_positive_decimal("crypto_fee", crypto_fee) if crypto_fee else ZERO
        self.__fiat_fee: RP2Decimal = configuration.type_check_positive_decimal("fiat_fee", fiat_fee) if fiat_fee else ZERO

        # After a transfer, the per-wallet application model is populated with artificial InTransactions that model the "to" part
        # of the transfer (these artificial InTransactions are not present in the universal application model). from_lot is only
        # populated in these artificial InTransactions and describes where the funds come from (due to the transfer). to_lots
        # describes where the funds go to (after the transfer), in every lot they come from, input lots included (see to_lots below).
        self.__from_lot: Optional[InTransaction] = InTransaction.type_check("from_lot", from_lot) if from_lot is not None else None
        self.__to_lots: Dict[Account, List[InTransaction]] = {}
        # The transaction that creates a derived lot (see create_derived_lot()): the transfer that brings its units to the wallet, or the lot
        # that the allocation at the switch takes them from. None for the lots of the input. It names the lot (see get_name()).
        if origin is not None and not isinstance(origin, AbstractTransaction):
            raise RP2TypeError(f"Parameter 'origin' is not of type AbstractTransaction: {origin}")
        self.__origin: Optional[AbstractTransaction] = origin

        # This field is also used only in the artificial InTransactions created for transfers in the per-wallet application model. For
        # each wallet these units were in before, it holds the lot they were part of there (a map from wallet -> InTransaction): when
        # the units come back to that wallet, they are returned to that lot (loop detection). Unlike from_lot, it never goes past a lot
        # created by the unused basis allocation: see originates_from below.
        self.__originates_from: Dict[Account, InTransaction] = {}

        self.__cost_basis_timestamp: Optional[datetime] = (
            configuration.type_check_timestamp_from_string("cost_basis_timestamp", cost_basis_timestamp) if cost_basis_timestamp else None
        )

        if spot_price == ZERO:
            raise RP2ValueError(f"{self.asset} {type(self).__name__} ({self.timestamp}, id {self.internal_id}): parameter 'spot_price' cannot be 0")

        # If fee is paid in crypto then convert it to fiat (it's needed for tax computation), if fee is paid in fiat, then crypto_fee = 0
        # (because no crypto is involved)
        if crypto_fee is not None and fiat_fee is None:
            self.__fiat_fee = self.__crypto_fee * self.spot_price
        elif crypto_fee is not None and fiat_fee is not None:
            raise RP2ValueError(
                f"{self.asset} {type(self).__name__} ({self.timestamp}, id {self.internal_id}): both 'crypto_fee' and 'fiat_fee' are defined: only one allowed"
            )

        # The fiat values of a derived lot (an artificial lot with from_lot, see create_derived_lot()) are a share of the values of a lot that
        # already passed the checks of the input: they are checked only for sign. They can be smaller than RP2Decimal's 13 decimals, which
        # compares them equal to zero: e.g. 0.000000001 units of a lot bought at $0.00001 per unit cost $0.00000000000001.
        is_derived_lot: bool = self.__from_lot is not None

        # Fiat in with/without fee are optional. They can be derived from crypto in, spot price and fiat fee, however some exchanges
        # provide them anyway. If they are provided use them as given by the exchange, if not compute them.
        self.__fiat_in_no_fee: RP2Decimal
        self.__fiat_in_with_fee: RP2Decimal
        if fiat_in_no_fee is None:
            self.__fiat_in_no_fee = self.__crypto_in * self.spot_price
        else:
            self.__fiat_in_no_fee = configuration.type_check_positive_decimal("fiat_in_no_fee", fiat_in_no_fee, non_zero=not is_derived_lot)
        if fiat_in_with_fee is None:
            self.__fiat_in_with_fee = self.__fiat_in_no_fee + self.__fiat_fee
        else:
            self.__fiat_in_with_fee = configuration.type_check_positive_decimal("fiat_in_with_fee", fiat_in_with_fee, non_zero=not is_derived_lot)

        if (
            self.transaction_type != TransactionType.BUY
            and self.transaction_type != TransactionType.GIFT
            and self.transaction_type != TransactionType.DONATE
            and not self.transaction_type.is_earn_type()
        ):
            raise RP2ValueError(
                f"{self.asset} {type(self).__name__} ({self.timestamp}, id {self.internal_id}): invalid transaction type {self.transaction_type}"
            )

        # The sale of the exchange whose purchase side this row is, if it's linked to it, and why the broker withheld the crypto_fee units of
        # this row from the units received, if it did (see linked_exchange.py). Only a BUY can be the purchase side of an exchange, of another
        # asset. A withholding needs the link, and withheld units (crypto_fee) fewer than the units received. Example: 1 BTC received for 30 ETH,
        # of which the broker withheld 0.001 BTC as a service fee: crypto_in 1, crypto_fee 0.001, exchange_out_asset ETH, the unique id of the
        # ETH sale as exchange_out_unique_id, and withholding service_fee. The input parser moves the withholding to the fee-only
        # out-transaction that models crypto_fee (see ods_parser.py).
        self.__exchange_link: Optional[ExchangeLink]
        self.__withholding: Optional[WithholdingPurpose]
        exchange_fields: _ExchangeFields = self.__get_exchange_fields(configuration, exchange_out_asset, exchange_out_unique_id, withholding)
        self.__exchange_link = exchange_fields.exchange_link
        self.__withholding = exchange_fields.withholding

        # If the values provided by the exchange doesn't match the computed one, log a warning. A derived lot doesn't: the lot it comes from
        # has the same mismatch, for all its units, and the warning was logged when that lot was created.
        if not is_derived_lot and not RP2Decimal.is_equal_within_precision(self.__crypto_in * self.spot_price, self.__fiat_in_no_fee, FIAT_DECIMAL_MASK):
            LOGGER.warning(
                "%s %s (%s, id %s): crypto_in * spot_price != fiat_in_no_fee: %f != %f",
                self.asset,
                type(self).__name__,
                self.timestamp,
                self.internal_id,
                self.__crypto_in * self.spot_price,
                self.__fiat_in_no_fee,
            )
        if not is_derived_lot and not RP2Decimal.is_equal_within_precision(self.__fiat_in_with_fee, self.__fiat_in_no_fee + self.__fiat_fee, FIAT_DECIMAL_MASK):
            LOGGER.warning(
                "%s %s (%s, id %s): fiat_in_with_fee != fiat_in_no_fee + fiat_fee: %f != %f",
                self.asset,
                type(self).__name__,
                self.timestamp,
                self.internal_id,
                self.__fiat_in_with_fee,
                self.__fiat_in_no_fee + self.__fiat_fee,
            )

    # The link to the sale of an exchange and the withholding of this row, from its fields, with their checks (see __init__()).
    def __get_exchange_fields(
        self, configuration: Configuration, exchange_out_asset: Optional[str], exchange_out_unique_id: Optional[str], withholding: Optional[str]
    ) -> _ExchangeFields:
        description: str = f"{self.asset} {type(self).__name__} ({self.timestamp}, id {self.internal_id})"
        exchange_link: Optional[ExchangeLink] = ExchangeLink.from_fields(configuration, description, exchange_out_asset, exchange_out_unique_id)
        withholding_purpose: Optional[WithholdingPurpose] = WithholdingPurpose.from_field(description, withholding)
        if exchange_link is not None:
            if self.transaction_type != TransactionType.BUY:
                raise RP2ValueError(
                    f"{description}: only a BUY in-transaction can be the purchase side of an exchange (exchange_out_asset and "
                    f"exchange_out_unique_id), not a {self.transaction_type.name}"
                )
            if exchange_link.asset == self.asset:
                raise RP2ValueError(f"{description}: an exchange gives one asset for another, so 'exchange_out_asset' can't be {self.asset}")
        if withholding_purpose is not None:
            if exchange_link is None:
                raise RP2ValueError(
                    f"{description}: 'withholding' needs the link to the sale of the exchange ('exchange_out_asset' and 'exchange_out_unique_id')"
                )
            if self.__crypto_fee <= ZERO:
                raise RP2ValueError(
                    f"{description}: 'withholding' says that the broker withheld the crypto_fee units from the units received, but crypto_fee is 0"
                )
            if self.__crypto_fee >= self.__crypto_in:
                raise RP2ValueError(
                    f"{description}: the units withheld by the broker (crypto_fee {self.__crypto_fee.normalize():f}) must be fewer than the units "
                    f"received (crypto_in {self.__crypto_in.normalize():f})"
                )
        return _ExchangeFields(exchange_link, withholding_purpose)

    def to_string(self, indent: int = 0, repr_format: bool = True, extra_data: Optional[List[str]] = None) -> str:
        self.configuration.type_check_positive_int("indent", indent)
        self.configuration.type_check_bool("repr_format", repr_format)
        if extra_data and not isinstance(extra_data, List):
            raise RP2TypeError(f"Parameter 'extra_data' is not of type List: {extra_data}")

        class_specific_data: List[str] = []
        stringify: Callable[[object], str] = repr
        if not repr_format:
            stringify = str
        to_lots_string_parts = [f"{exchange}: {', '.join(t.internal_id for t in transactions)}" for exchange, transactions in self.to_lots.items()]
        class_specific_data = [
            f"exchange={stringify(self.exchange)}",
            f"holder={stringify(self.holder)}",
            f"transaction_type={stringify(self.transaction_type)}",
            f"spot_price={self.spot_price:.4f}",
            f"crypto_in={self.crypto_in:.8f}",
            f"fiat_fee={self.fiat_fee:.4f}",
            f"fiat_in_no_fee={self.fiat_in_no_fee:.4f}",
            f"fiat_in_with_fee={self.fiat_in_with_fee:.4f}",
            f"unique_id={self.unique_id}",
            f"is_taxable={stringify(self.is_taxable())}",
            f"fiat_taxable_amount={self.fiat_taxable_amount:.4f}",
            f"from_lot={self.from_lot.internal_id if self.from_lot is not None else ''}",
            f"to_lots={', '.join(to_lots_string_parts)}",
            f"cost_basis_timestamp={stringify(self.cost_basis_timestamp.strftime('%Y-%m-%d %H:%M:%S.%f %z'))}",
        ]
        if self.exchange_link is not None:
            class_specific_data.append(f"exchange_link={self.exchange_link}")
        if self.withholding is not None:
            class_specific_data.append(f"withholding={self.withholding.value}")
        if extra_data:
            class_specific_data.extend(extra_data)

        return super().to_string(indent=indent, repr_format=repr_format, extra_data=class_specific_data)

    @property
    def exchange(self) -> str:
        return self.__exchange

    @property
    def holder(self) -> str:
        return self.__holder

    @property
    def crypto_in(self) -> RP2Decimal:
        return self.__crypto_in

    @property
    def crypto_fee(self) -> RP2Decimal:
        return self.__crypto_fee

    # The sale of the exchange that this purchase is linked to, if any (see linked_exchange.py).
    @property
    def exchange_link(self) -> Optional[ExchangeLink]:
        return self.__exchange_link

    # Why the broker withheld the crypto_fee units from the units received, if it did (see linked_exchange.py). The input parser moves it to
    # the fee-only out-transaction that models crypto_fee.
    @property
    def withholding(self) -> Optional[WithholdingPurpose]:
        return self.__withholding

    @property
    def fiat_in_no_fee(self) -> RP2Decimal:
        return self.__fiat_in_no_fee

    @property
    def fiat_in_with_fee(self) -> RP2Decimal:
        return self.__fiat_in_with_fee

    @property
    def fiat_fee(self) -> RP2Decimal:
        return self.__fiat_fee

    @property
    def crypto_taxable_amount(self) -> RP2Decimal:
        if self.is_taxable():
            return self.__crypto_in
        return ZERO

    @property
    def fiat_taxable_amount(self) -> RP2Decimal:
        if self.is_taxable():
            # InTransactions that have is_taxable() set to True should not have any fees, but we return fiat_in_with_fee conservatively
            return self.fiat_in_with_fee
        return ZERO

    @property
    def crypto_deduction(self) -> RP2Decimal:
        return ZERO

    @property
    def fiat_deduction(self) -> RP2Decimal:
        return ZERO

    @property
    def crypto_balance_change(self) -> RP2Decimal:
        return self.crypto_in

    @property
    def fiat_balance_change(self) -> RP2Decimal:
        return self.fiat_in_with_fee

    # Returns True if crypto fee was passed in to the constructor, False if fiat_fee was passed
    @property
    def is_crypto_fee_defined(self) -> bool:
        return self.crypto_fee > ZERO

    # This is only populated in artificial InTransactions of the per-wallet application model and describes where the funds come from
    # (i.e. the from part of an IntraTransaction that moved these funds).
    @property
    def from_lot(self) -> Optional["InTransaction"]:
        return self.__from_lot

    # Where the funds of this lot go to after transfers, in the last transfer analysis of its asset (per-wallet application): for each
    # wallet, the artificial InTransactions created there with funds of this lot, directly or through other wallets. Unlike from_lot, it's
    # populated in input lots too, and each analysis starts by emptying it (see TransferAnalyzer._clear_to_lots()). Example: buy 2 coins on
    # Coinbase (lot i1), send them to Kraken (lot t1/-1 there) and then to BlockFi (lot t2/-2 there): i1.to_lots is
    # {Kraken: [t1/-1], BlockFi: [t2/-2]} and t1/-1.to_lots is {BlockFi: [t2/-2]}.
    @property
    def to_lots(self) -> Dict[Account, List["InTransaction"]]:
        return self.__to_lots

    # This is only populated in artificial InTransactions created for transfers in the per-wallet application model. For every wallet the
    # funds were in during per-wallet application, it gives the lot they were part of in that wallet: always a lot that was actually held
    # in that wallet, so that the funds can be returned to it when they come back.
    # from_lot is a different kind of link: it leads back to where the cost basis came from, and it continues past the allocation of
    # unused basis to the input lot bought before the switch. That input lot is history, not something a wallet holds after the switch.
    # Example: buy 10 units in wallet A in 2024; at the switch they are allocated to A as lot X (from_lot = the 2024 purchase). In 2025 move
    # 4 units A -> B (lot Y in B, from_lot = X) and then back B -> A: originates_from of Y is {A: X}, so the 4 units go back to X, which
    # holds 10 units again. Following from_lot instead would reach the 2024 purchase, which no wallet holds after the switch.
    @property
    def originates_from(self) -> Dict[Account, "InTransaction"]:
        return self.__originates_from

    # The transaction that created this lot, if RP2 created it (see create_derived_lot()): the transfer that brought its units to its wallet,
    # or the lot it was allocated from at the switch. None for the lots of the input.
    @property
    def origin(self) -> Optional[AbstractTransaction]:
        return self.__origin

    # A lot that RP2 created (see create_derived_lot()) is named by its unique id, which starts with the one of its origin (e.g. t1/-1 for a lot
    # created by transfer t1, i1/-5 for a piece of lot i1 allocated at the switch). If its origin has no unique id, it's named by its number
    # and the row of its origin in the input (C14 of the third review of eprbell/rp2#155): e.g. -1 of the transfer in row 11 of the B1 input
    # sheet, or -5 of the lot in row 3 of the B1 input sheet. Before, these were /-1 and /-5. The lots of the input are named by their unique
    # id or row (see AbstractTransaction.get_name()).
    def get_name(self, texts: TransactionNameTexts = ENGLISH_NAME_TEXTS) -> str:
        if self.__origin is None or self.__origin.unique_id:
            return super().get_name(texts)
        text: str = texts.lot_of_lot if isinstance(self.__origin, InTransaction) else texts.lot_of_transfer
        return text.format(self.row, self.__origin.get_name(texts))

    # The lot this lot originates from via transfers or allocations (itself, if it's not artificial).
    @property
    def original_lot(self) -> "InTransaction":
        result: InTransaction = self
        while result.from_lot is not None:
            result = result.from_lot
        return result

    @property
    def cost_basis_timestamp(self) -> datetime:
        return self.__cost_basis_timestamp if self.__cost_basis_timestamp else self.timestamp

    # Artificial InTransactions (from_lot is not None) model funds moving between the taxpayer's own wallets: they are never income, even if
    # the lot they come from was earned.
    def is_taxable(self) -> bool:
        return self.transaction_type.is_earn_type() and self.from_lot is None

    def is_earning(self) -> bool:
        return self.is_taxable()


# A lot as error messages name it, so that the user can find it in the input: its unique id, its wallet and the row of the input sheet of
# the input lot it comes from (the lot itself, if it's an input lot). Examples: "lot i1 of Coinbase/Bob (row 3 of the B1 input sheet)" and,
# for a lot created by transfer t1, "lot t1/-4 of Kraken/Bob (from row 3 of the B1 input sheet)". A lot created by a transfer without unique
# id is named after the transfer's row (see get_name()): "lot -4 of the transfer in row 11 of the B1 input sheet, in Kraken/Bob (from row 3
# of the B1 input sheet)". Before, it was "lot /-4 of Kraken/Bob".
def _get_lot_description(lot: InTransaction) -> str:
    row: str = f"row {lot.original_lot.row} of the {lot.asset} input sheet"
    if lot.from_lot is not None:
        row = f"from {row}"
    if lot.origin is not None and not lot.origin.unique_id:
        return f"lot {lot.get_name()}, in {lot.exchange}/{lot.holder} ({row})"
    unique_id: str = f" {lot.unique_id}" if lot.unique_id else ""
    return f"lot{unique_id} of {lot.exchange}/{lot.holder} ({row})"
