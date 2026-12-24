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

from enum import Enum
from typing import Dict, NamedTuple, Optional, Set

from rp2.configuration import Configuration
from rp2.localization import _
from rp2.rp2_error import RP2TypeError, RP2ValueError


class TransactionType(Enum):
    AIRDROP = "airdrop"
    BUY = "buy"
    DONATE = "donate"
    FEE = "fee"
    GIFT = "gift"
    HARDFORK = "hardfork"
    INCOME = "income"
    INTEREST = "interest"
    LOST = "lost"
    MINING = "mining"
    MOVE = "move"
    SELL = "sell"
    STAKING = "staking"
    WAGES = "wages"

    @classmethod
    def has_value(cls, value: str) -> bool:
        return value in _transaction_type_values

    @classmethod
    def type_check_from_string(cls, name: str, transaction_type: str) -> "TransactionType":
        Configuration.type_check_string(name, transaction_type)
        if not TransactionType.has_value(transaction_type.lower()):
            raise RP2ValueError(f"Parameter '{name}' has invalid transaction type value: {transaction_type}")
        return TransactionType[transaction_type.upper()]

    @classmethod
    def type_check(cls, name: str, transaction_type: "TransactionType") -> "TransactionType":
        Configuration.type_check_parameter_name(name)
        if not isinstance(transaction_type, cls):
            raise RP2TypeError(f"Parameter '{name}' is not of type {cls.__name__}: {transaction_type}")
        return transaction_type

    def is_earn_type(self) -> bool:
        return self in _transaction_type_earn_values

    def get_translation(self) -> str:
        return _transaction_type_values_to_translation[self]


_transaction_type_values: Set[str] = {item.value for item in TransactionType}
_transaction_type_earn_values: Set[TransactionType] = {
    TransactionType.AIRDROP,
    TransactionType.HARDFORK,
    TransactionType.INCOME,
    TransactionType.INTEREST,
    TransactionType.MINING,
    TransactionType.STAKING,
    TransactionType.WAGES,
}
_transaction_type_values_to_translation: Dict[TransactionType, str] = {
    TransactionType.AIRDROP: _("airdrop"),
    TransactionType.BUY: _("buy"),
    TransactionType.DONATE: _("donate"),
    TransactionType.FEE: _("fee"),
    TransactionType.GIFT: _("gift"),
    TransactionType.HARDFORK: _("hardfork"),
    TransactionType.INCOME: _("income"),
    TransactionType.INTEREST: _("interest"),
    TransactionType.LOST: _("lost"),
    TransactionType.MINING: _("mining"),
    TransactionType.MOVE: _("move"),
    TransactionType.SELL: _("sell"),
    TransactionType.STAKING: _("staking"),
    TransactionType.WAGES: _("wages"),
}


# The sale of a crypto-to-crypto exchange that a row of the input refers to with its exchange_out_asset and exchange_out_unique_id fields
# (see linked_exchange.py): the asset given and the unique id of its OUT row. Example: the purchase of 0.1 BTC paid with 2 ETH (an IN row of
# the BTC sheet) refers to the sale of the 2 ETH (an OUT row of the ETH sheet with unique id x7) with ExchangeLink("ETH", "x7").
class ExchangeLink(NamedTuple):
    asset: str
    unique_id: str

    # The link of the exchange_out_asset and exchange_out_unique_id fields of a row, or None if both are blank. description names the row
    # in the errors. The unique id is read like the unique_id field (see AbstractTransaction), so that the two can be compared.
    @classmethod
    def from_fields(cls, configuration: Configuration, description: str, asset: Optional[object], unique_id: Optional[object]) -> Optional["ExchangeLink"]:
        asset_text: Optional[str] = _get_field_text(asset)
        unique_id_text: Optional[str] = _get_field_text(unique_id)
        if asset_text is None and unique_id_text is None:
            return None
        if asset_text is None or unique_id_text is None:
            raise RP2ValueError(
                f"{description}: 'exchange_out_asset' and 'exchange_out_unique_id' go together (the asset and the unique id of the sale of the "
                "exchange): give both or neither"
            )
        return cls(configuration.type_check_asset("exchange_out_asset", asset_text), unique_id_text)

    def __str__(self) -> str:
        return f"{self.asset}/{self.unique_id}"


# Why a broker withheld units of the asset received in an exchange (the withholding field of an IN row, see linked_exchange.py): to pay for
# its services (service_fee) or as backup withholding of income tax (backup_withholding). A blank field means no withholding.
class WithholdingPurpose(Enum):
    BACKUP_WITHHOLDING = "backup_withholding"
    SERVICE_FEE = "service_fee"

    # The purpose of the withholding field of a row, or None if it's blank. description names the row in the errors.
    @classmethod
    def from_field(cls, description: str, value: Optional[object]) -> Optional["WithholdingPurpose"]:
        text: Optional[str] = _get_field_text(value)
        if text is None:
            return None
        for purpose in cls:
            if text.lower() == purpose.value:
                return purpose
        raise RP2ValueError(f"{description}: invalid 'withholding' value '{text}': use service_fee or backup_withholding, or leave it blank")


# The text of an optional field of the input, or None if it's blank. Numbers are read like the unique_id field (e.g. 7.0 is "7.0").
def _get_field_text(value: Optional[object]) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, (str, int, float)):
        raise RP2TypeError(f"Field value is not a string or a number: {value!r}")
    text: str = str(value).strip()
    return text or None


class EntrySetType(Enum):
    IN = "in"
    INTRA = "intra"
    MIXED = "mixed"
    OUT = "out"

    @classmethod
    def has_value(cls, value: str) -> bool:
        return value in _entry_set_type_values

    @classmethod
    def get_entry_set_type_from_string(cls, entry_set_type: str) -> Optional["EntrySetType"]:
        if not isinstance(entry_set_type, str):
            # Disable mypy because otherwise it warns about unreachable code (we still want this runtime check)
            return None  # type: ignore
        if not EntrySetType.has_value(entry_set_type.lower()):
            return None
        return EntrySetType[entry_set_type.upper()]

    @classmethod
    def type_check_from_string(cls, name: str, entry_set_type: str) -> "EntrySetType":
        Configuration.type_check_string(name, entry_set_type)
        if not isinstance(entry_set_type, str):
            raise RP2TypeError(f"Parameter '{name}' is not of type string: {entry_set_type}")
        result = cls.get_entry_set_type_from_string(entry_set_type)
        if result is None:
            raise RP2ValueError(f"Parameter '{name}' has invalid entry set type value: {entry_set_type}")
        return result

    @classmethod
    def type_check(cls, name: str, entry_set_type: "EntrySetType") -> "EntrySetType":
        Configuration.type_check_parameter_name(name)
        if not isinstance(entry_set_type, cls):
            raise RP2TypeError(f"Parameter '{name}' is not of type {cls.__name__}: {entry_set_type}")
        return entry_set_type


_entry_set_type_values: Set[str] = {item.value for item in EntrySetType}
