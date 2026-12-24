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

from typing import Callable, List, Optional

from rp2.abstract_transaction import ENGLISH_NAME_TEXTS, AbstractTransaction, TransactionNameTexts
from rp2.configuration import Configuration
from rp2.entry_types import ExchangeLink, TransactionType, WithholdingPurpose
from rp2.in_transaction import InTransaction
from rp2.logger import LOGGER
from rp2.rp2_decimal import FIAT_DECIMAL_MASK, ZERO, RP2Decimal
from rp2.rp2_error import RP2TypeError, RP2ValueError


# pylint: disable=too-many-branches
class OutTransaction(AbstractTransaction):  # pylint: disable=too-many-public-methods
    def __init__(
        self,
        configuration: Configuration,
        timestamp: str,
        asset: str,
        exchange: str,
        holder: str,
        transaction_type: str,
        spot_price: RP2Decimal,
        crypto_out_no_fee: RP2Decimal,
        crypto_fee: RP2Decimal,
        crypto_out_with_fee: Optional[RP2Decimal] = None,
        fiat_out_no_fee: Optional[RP2Decimal] = None,
        fiat_fee: Optional[RP2Decimal] = None,
        row: Optional[int] = None,
        unique_id: Optional[str] = None,
        notes: Optional[str] = None,
        exchange_out_asset: Optional[str] = None,
        exchange_out_unique_id: Optional[str] = None,
        withholding: Optional[str] = None,
        fiat_exchange_costs: Optional[RP2Decimal] = None,
        crypto_fee_of: Optional[InTransaction] = None,
    ) -> None:
        super().__init__(configuration, timestamp, asset, transaction_type, spot_price, row, unique_id, notes)

        self.__exchange: str = configuration.type_check_exchange("exchange", exchange)
        self.__holder: str = configuration.type_check_holder("holder", holder)
        # The purchase whose crypto fee this out-transaction models, if the input parser created it for that (see ods_parser.py). It names the
        # out-transaction (see get_name()).
        self.__crypto_fee_of: Optional[InTransaction] = InTransaction.type_check("crypto_fee_of", crypto_fee_of) if crypto_fee_of is not None else None
        self.__crypto_out_no_fee: RP2Decimal
        self.__crypto_fee: RP2Decimal
        self.__fiat_out_with_fee: RP2Decimal
        self.__fiat_out_no_fee: RP2Decimal

        if self.transaction_type == TransactionType.FEE:
            self.__crypto_out_no_fee = configuration.type_check_positive_decimal("crypto_out_no_fee", crypto_out_no_fee)
            if self.__crypto_out_no_fee != ZERO:
                raise RP2ValueError(
                    f"{self.asset} {type(self).__name__} ({self.timestamp}, id {self.internal_id}): fee-typed transaction has non-zero 'crypto_out_no_fee'"
                )
            self.__crypto_fee = configuration.type_check_positive_decimal("crypto_fee", crypto_fee, non_zero=True)
        else:
            if spot_price == ZERO:
                raise RP2ValueError(f"{self.asset} {type(self).__name__} ({self.timestamp}, id {self.internal_id}): parameter 'spot_price' cannot be 0")
            self.__crypto_out_no_fee = configuration.type_check_positive_decimal("crypto_out_no_fee", crypto_out_no_fee, non_zero=True)
            self.__crypto_fee = configuration.type_check_positive_decimal("crypto_fee", crypto_fee)

        # Crypto out with fee is optional. It can be derived from crypto out (no fee) and crypto fee, however some exchanges
        # provide it anyway. If it is provided use it as given by the exchange, if not compute it.
        if crypto_out_with_fee is None:
            self.__crypto_out_with_fee = self.__crypto_out_no_fee + self.crypto_fee
        else:
            self.__crypto_out_with_fee = configuration.type_check_positive_decimal("crypto_out_with_fee", crypto_out_with_fee, non_zero=True)

        # Fiat out without fee and fiat fee are optional. They can be derived from crypto out (no fee), spot price and crypto fee,
        # however some exchanges provide them anyway. If they are provided use them as given by the exchange, if not compute them.
        if fiat_out_no_fee is None:
            self.__fiat_out_no_fee = self.__crypto_out_no_fee * self.spot_price
        else:
            self.__fiat_out_no_fee = configuration.type_check_positive_decimal("fiat_out_no_fee", fiat_out_no_fee, non_zero=True)
        if fiat_fee is None:
            self.__fiat_fee = self.__crypto_fee * self.spot_price
        else:
            self.__fiat_fee = configuration.type_check_positive_decimal("fiat_fee", fiat_fee)
        self.__fiat_out_with_fee = self.__fiat_out_no_fee + self.__fiat_fee

        if self.transaction_type not in (
            TransactionType.DONATE,
            TransactionType.FEE,
            TransactionType.GIFT,
            TransactionType.LOST,
            TransactionType.SELL,
            TransactionType.STAKING,
        ):
            raise RP2ValueError(
                f"{self.asset} {type(self).__name__} ({self.timestamp}, id {self.internal_id}): invalid transaction type {self.transaction_type}"
            )

        # The sale of the exchange that this fee was paid to effect, if it's linked to it, and why the broker withheld its units from the units
        # received in the exchange, if it did (see linked_exchange.py). Only a FEE out-transaction can be linked to an exchange: e.g. a fee of 2
        # USDC paid for the exchange of 30 ETH for 1 BTC. The withholding is set only on the fee-only out-transactions that model the withheld
        # units of a purchase (see ods_parser.py): in the input, it's a field of the IN row.
        description: str = f"{self.asset} {type(self).__name__} ({self.timestamp}, id {self.internal_id})"
        self.__exchange_link: Optional[ExchangeLink] = ExchangeLink.from_fields(configuration, description, exchange_out_asset, exchange_out_unique_id)
        self.__withholding: Optional[WithholdingPurpose] = WithholdingPurpose.from_field(description, withholding)
        if self.__exchange_link is not None and self.transaction_type != TransactionType.FEE:
            raise RP2ValueError(
                f"{description}: only a FEE out-transaction can be linked to the sale of an exchange (exchange_out_asset and "
                f"exchange_out_unique_id), as a fee paid to effect it, not a {self.transaction_type.name}"
            )
        if self.__withholding is not None and self.__exchange_link is None:
            raise RP2ValueError(f"{description}: 'withholding' needs the link to the sale of the exchange ('exchange_out_asset' and 'exchange_out_unique_id')")

        # The costs of the exchange whose sale this is, recorded in other rows (the fees of its purchase and the FEE rows linked to it), when
        # the country allocates them to the sale (see linked_exchange.py and ExchangeCostTreatment): they reduce the amount realized, so they
        # can't be more than the value of the sale. Example: 30 ETH sold for $300 in an exchange with a $5 fee on the purchase side: the taxable
        # amount is $295.
        self.__fiat_exchange_costs: RP2Decimal = (
            configuration.type_check_positive_decimal("fiat_exchange_costs", fiat_exchange_costs) if fiat_exchange_costs is not None else ZERO
        )
        if self.__fiat_exchange_costs > ZERO:
            if self.transaction_type != TransactionType.SELL:
                raise RP2ValueError(f"{description}: only a SELL out-transaction can have the costs of an exchange, not a {self.transaction_type.name}")
            if self.__fiat_exchange_costs > self.__fiat_out_no_fee:
                raise RP2ValueError(
                    f"{description}: the costs of the exchange ({self.__fiat_exchange_costs.normalize():f}) are more than the value of the sale "
                    f"({self.__fiat_out_no_fee.normalize():f})"
                )

        # If the values provided by the exchange doesn't match the computed one, log a warning. Units are compared with RP2Decimal's precision
        # (13 decimals) and shown as they are: RP2 uses crypto_out_with_fee for the units that leave the wallet (in the balances too). Example:
        # crypto_out_no_fee = 1, crypto_fee = 0.01 and crypto_out_with_fee = 1.01000001.
        if self.__crypto_out_with_fee != self.__crypto_out_no_fee + self.__crypto_fee:
            LOGGER.warning(
                "%s %s (%s, id %s): crypto_out_with_fee != crypto_out_no_fee + crypto_fee: %s != %s (crypto_out_with_fee is used)",
                self.asset,
                type(self).__name__,
                self.timestamp,
                self.internal_id,
                self.__crypto_out_with_fee,
                self.__crypto_out_no_fee + self.__crypto_fee,
            )

        if not RP2Decimal.is_equal_within_precision(self.__crypto_fee * self.spot_price, self.__fiat_fee, FIAT_DECIMAL_MASK):
            LOGGER.warning(
                "%s %s (%s, id %s): crypto_fee * spot_price != fiat_fee: %f != %f",
                self.asset,
                type(self).__name__,
                self.timestamp,
                self.internal_id,
                self.__crypto_fee * self.spot_price,
                self.__fiat_fee,
            )

        if not RP2Decimal.is_equal_within_precision(self.__crypto_out_no_fee * self.spot_price, self.__fiat_out_no_fee, FIAT_DECIMAL_MASK):
            LOGGER.warning(
                "%s %s (%s, id %s): crypto_out_no_fee * spot_price != fiat_out_no_fee: %f != %f",
                self.asset,
                type(self).__name__,
                self.timestamp,
                self.internal_id,
                self.__crypto_out_no_fee * self.spot_price,
                self.__fiat_out_no_fee,
            )

    def to_string(self, indent: int = 0, repr_format: bool = True, extra_data: Optional[List[str]] = None) -> str:
        self.configuration.type_check_positive_int("indent", indent)
        self.configuration.type_check_bool("repr_format", repr_format)
        if extra_data and not isinstance(extra_data, List):
            raise RP2TypeError(f"Parameter 'extra_data' is not of type List: {extra_data}")

        class_specific_data: List[str] = []
        stringify: Callable[[object], str] = repr
        if not repr_format:
            stringify = str
        class_specific_data = [
            f"exchange={stringify(self.exchange)}",
            f"holder={stringify(self.holder)}",
            f"transaction_type={stringify(self.transaction_type)}",
            f"spot_price={self.spot_price:.4f}",
            f"crypto_out_no_fee={self.crypto_out_no_fee:.8f}",
            f"crypto_fee={self.crypto_fee:.8f}",
            f"unique_id={self.unique_id}",
            f"is_taxable={stringify(self.is_taxable())}",
            f"fiat_taxable_amount={self.fiat_taxable_amount:.4f}",
        ]
        if self.exchange_link is not None:
            class_specific_data.append(f"exchange_link={self.exchange_link}")
        if self.withholding is not None:
            class_specific_data.append(f"withholding={self.withholding.value}")
        if self.fiat_exchange_costs > ZERO:
            class_specific_data.append(f"fiat_exchange_costs={self.fiat_exchange_costs:.4f}")
        if extra_data:
            class_specific_data.extend(extra_data)

        return super().to_string(indent=indent, repr_format=repr_format, extra_data=class_specific_data)

    @property
    def exchange(self) -> str:
        return self.__exchange

    @property
    def holder(self) -> str:
        return self.__holder

    # The sale of the exchange that this fee was paid to effect, if it's linked to it (see linked_exchange.py).
    @property
    def exchange_link(self) -> Optional[ExchangeLink]:
        return self.__exchange_link

    # Why the broker withheld the units of this fee from the units received in the exchange, if it did (see linked_exchange.py).
    @property
    def withholding(self) -> Optional[WithholdingPurpose]:
        return self.__withholding

    # The purchase whose crypto fee this out-transaction models, if the input parser created it for that (see ods_parser.py), else None.
    @property
    def crypto_fee_of(self) -> Optional[InTransaction]:
        return self.__crypto_fee_of

    # The out-transaction that the input parser creates for the crypto fee of a purchase has the unique id of the purchase, which names it, as
    # in RP2 1.7.2. If the purchase has no unique id, it's named after the purchase's row (C14 of the third review of eprbell/rp2#155): e.g.
    # crypto fee of row 3 of the B1 input sheet. Before, it had no name. The out-transactions of the input are named by their unique id or row
    # (see AbstractTransaction.get_name()).
    def get_name(self, texts: TransactionNameTexts = ENGLISH_NAME_TEXTS) -> str:
        if self.__crypto_fee_of is None or self.unique_id:
            return super().get_name(texts)
        return texts.crypto_fee.format(self.__crypto_fee_of.get_name(texts))

    @property
    def crypto_out_no_fee(self) -> RP2Decimal:
        return self.__crypto_out_no_fee

    @property
    def crypto_out_with_fee(self) -> RP2Decimal:
        return self.__crypto_out_with_fee

    @property
    def crypto_fee(self) -> RP2Decimal:
        return self.__crypto_fee

    @property
    def fiat_out_no_fee(self) -> RP2Decimal:
        return self.__fiat_out_no_fee

    @property
    def fiat_out_with_fee(self) -> RP2Decimal:
        return self.__fiat_out_with_fee

    @property
    def fiat_fee(self) -> RP2Decimal:
        return self.__fiat_fee

    # IRS Publication 544 (https://www.irs.gov/publications/p544) explains that sale expenses are deducted from the sale price
    # (see "Example 1" in the "Gain or Loss From Sales and Exchanges" section). A less formal explanation:
    # https://taxbit.com/cryptocurrency-tax-guide. Therefore the fee is considered a deduction and the outgoing amount is not.
    @property
    def crypto_taxable_amount(self) -> RP2Decimal:
        if self.transaction_type == TransactionType.FEE:
            return self.crypto_fee
        return self.crypto_out_no_fee

    # The amount realized: for a sale in an exchange, net of the costs of the exchange recorded in other rows (see fiat_exchange_costs).
    @property
    def fiat_taxable_amount(self) -> RP2Decimal:
        if self.transaction_type == TransactionType.FEE:
            return self.fiat_fee
        return self.fiat_out_no_fee - self.fiat_exchange_costs

    # The costs of the exchange whose sale this is, recorded in other rows of the input, when the country allocates them to the sale (see
    # linked_exchange.py): they reduce the taxable amount.
    @property
    def fiat_exchange_costs(self) -> RP2Decimal:
        return self.__fiat_exchange_costs

    @property
    def crypto_deduction(self) -> RP2Decimal:
        return self.crypto_fee

    @property
    def fiat_deduction(self) -> RP2Decimal:
        return self.fiat_fee

    @property
    def crypto_balance_change(self) -> RP2Decimal:
        return self.crypto_out_with_fee

    @property
    def fiat_balance_change(self) -> RP2Decimal:
        return self.fiat_out_with_fee

    def is_taxable(self) -> bool:
        return True

    def is_earning(self) -> bool:
        return False
