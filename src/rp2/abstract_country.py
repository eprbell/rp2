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


from datetime import date, datetime
from enum import Enum
from typing import TYPE_CHECKING, AbstractSet, Callable, List, Optional, Set, Type, TypeVar, cast

from pycountry import countries, currencies

from rp2.application_policy import UNIVERSAL_APPLICATION_POLICY, ApplicationPolicy
from rp2.rp2_error import RP2TypeError, RP2ValueError

# Only for annotations: per_wallet_policy and entry_types import modules that import this one.
if TYPE_CHECKING:
    from rp2.entry_types import WithholdingPurpose
    from rp2.per_wallet_policy import AbstractPerWalletPolicy

_T = TypeVar("_T")


# How a country treats the coins paid as the fee of a transfer between the taxpayer's own wallets (crypto_sent - crypto_received). Every
# country plugin states it (see AbstractCountry.get_transfer_fee_treatment()), so that shared code doesn't apply the rule of one country to
# the others. RP2 supports one treatment for now:
# - DISPOSAL: the fee coins are disposed of, with a gain or loss computed like a sale at the spot price of the transfer, also when their value
#   rounds to zero at RP2's precision. Example: 0.004 coins that cost $400 and are worth $0.00000000000004 at the time of the transfer are
#   a $400 loss. A fee of fewer coins than RP2's precision (e.g. 0.00000000000004 coins) is zero, whatever its value: the transfer has no
#   fee (see IntraTransaction.is_taxable()).
class TransferFeeTreatment(Enum):
    DISPOSAL = "disposal"


# How a country treats the costs of a crypto-to-crypto exchange whose rows are linked in the input (see linked_exchange.py).
class ExchangeCostTreatment(Enum):
    # As without the link (RP2 1.7.2): the fees of the purchase are part of the cost basis of the asset received, and a fee paid in another
    # asset (a FEE row) is a disposal of that asset that doesn't change the sale.
    ACQUISITION = "acquisition"
    # The costs of the exchange reduce the amount realized of the sale of the asset given, and aren't part of the cost basis of the asset
    # received: the fees of the purchase (a cash fee, or a crypto fee paid with units held before) and the value of the FEE rows linked to
    # the exchange. Units paid as a fee are still a disposal, with their gain or loss. Example: 30 ETH worth $300 exchanged for 1 BTC worth
    # $300 with a $5 cash fee: the sale of the ETH has an amount realized of $295, and the BTC has a cost basis of $300 instead of $305.
    DISPOSITION = "disposition"


# How a country treats the units of an asset that a broker withheld from the units received in an exchange whose rows are linked in the
# input, for the purpose that the input states (see WithholdingPurpose and linked_exchange.py).
class WithholdingTreatment(Enum):
    # As without the withholding (RP2 1.7.2): the withheld units are a crypto fee of the purchase, paid with units held before, which the
    # accounting method picks: a disposal, with its gain or loss.
    CRYPTO_FEE = "crypto_fee"
    # The withheld units are units received in the exchange, which pay a fee for it: they have no gain or loss, and their value is a fee of
    # the purchase, which goes where the country puts the costs of the exchange (see ExchangeCostTreatment). The purchase becomes a lot of the
    # units kept. Example: 1 BTC worth $300 received, of which the broker withheld 0.1 BTC as a service fee: a lot of 0.9 BTC worth $270,
    # with a fee of $30 (with DISPOSITION, the lot has a cost basis of $270, and the amount realized of the sale is $30 lower).
    WITHHELD_FEE = "withheld_fee"
    # The withheld units are units received in the exchange, which pay a tax that the broker withheld (e.g. backup withholding): they have no
    # gain or loss, and their value isn't a cost of the exchange, so the sale doesn't change. The purchase becomes a lot of the units kept,
    # with their value as cost basis, and RP2 logs the tax withheld. Example: 1 BTC worth $300 received, of which the broker withheld 0.1 BTC
    # as backup withholding: a lot of 0.9 BTC with a cost basis of $270, and $30 of tax withheld.
    WITHHELD_TAX = "withheld_tax"


class AbstractCountry:
    @classmethod
    def type_check(cls, name: str, instance: "AbstractCountry") -> "AbstractCountry":
        if not isinstance(name, str):
            raise RP2TypeError(f"Parameter name is not a string: {repr(name)}")
        if not isinstance(instance, cls):
            raise RP2TypeError(f"Parameter '{name}' is not of type {cls.__name__}: {instance}")
        return instance

    def __init__(
        self,
        country_iso_code: str,  # ISO 3166-1 alpha-2
        currency_iso_code: str,  # ISO 4217
    ) -> None:
        if not isinstance(country_iso_code, str):
            raise RP2TypeError(f"Parameter 'country_iso_code' has non-string value {repr(country_iso_code)}")
        if not isinstance(currency_iso_code, str):
            raise RP2TypeError(f"Parameter 'currency_iso_code' has non-string value {repr(currency_iso_code)}")

        if not (country_iso_code == "generic" or countries.get(alpha_2=country_iso_code)):
            raise RP2ValueError(f"Parameter 'country_iso_code' has non-ISO-3166-1 alpha-2 format value {country_iso_code}.")
        if not currencies.get(alpha_3=currency_iso_code):
            raise RP2ValueError(f"Parameter 'currency_iso_code' has non-ISO-4217 format value {currency_iso_code}.")

        self.__country_iso_code = country_iso_code
        self.__currency_iso_code = currency_iso_code

    def __str__(self) -> str:
        output: List[str] = []
        output.append(f"{type(self).__name__}:")
        output.append(f"  country_iso_code={str(self.country_iso_code)}")
        output.append(f"  currency_iso_code={str(self.currency_iso_code)}")
        output.append(f"  long_term_capital_gain_period={str(self.get_long_term_capital_gain_period())}")
        return "\n".join(output)

    def __repr__(self) -> str:
        output: List[str] = []
        output.append(f"{type(self).__name__}(")
        output.append(f"country_iso_code={str(self.country_iso_code)}")
        output.append(f", currency_iso_code={str(self.currency_iso_code)}")
        output.append(f", long_term_capital_gain_period={str(self.get_long_term_capital_gain_period())}")
        output.append(")")
        return "".join(output)

    @property
    def country_iso_code(self) -> str:
        return self.__country_iso_code

    @property
    def currency_iso_code(self) -> str:
        return self.__currency_iso_code

    # Measured in days: see is_long_term_capital_gain()
    def get_long_term_capital_gain_period(self) -> int:
        raise NotImplementedError("Abstract function")

    # True if an asset acquired at acquisition_timestamp and disposed of at disposal_timestamp was held long enough to be long-term. The
    # default counts whole days (24-hour periods, so the time zone doesn't change them): the gain is long-term if at least
    # get_long_term_capital_gain_period() days passed, as in RP2 1.7.2. Example with 365 days: bought on 2021-03-01 at noon, sold on
    # 2022-03-01 at noon (365 days) is long-term, and sold at 11:59 AM (1 minute less) is short-term. Countries whose law measures the holding
    # period by calendar dates override it (see the US plugin). The timestamps are in the tax time zone (see Configuration.tax_timezone).
    def is_long_term_capital_gain(self, acquisition_timestamp: datetime, disposal_timestamp: datetime) -> bool:
        return (disposal_timestamp - acquisition_timestamp).days >= self.get_long_term_capital_gain_period()

    # Default accounting method to use if the user doesn't specify one on the command line
    def get_default_accounting_method(self) -> str:
        raise NotImplementedError("Abstract function")

    # Set of accounting methods accepted in the country
    def get_accounting_methods(self) -> Set[str]:
        raise NotImplementedError("Abstract function")

    # Default set of generators to use if the user doesn't specify them on the command line
    def get_report_generators(self) -> Set[str]:
        raise NotImplementedError("Abstract function")

    # Default language to use at report generation if the user doesn't specify it on the command line (in ISO 639-1 format)
    def get_default_generation_language(self) -> str:
        raise NotImplementedError("Abstract function")

    # Which application modes (universal, per-wallet) the country allows in each tax year, and the default one. The default policy is
    # universal application in every year: countries that require per-wallet application override it.
    def get_application_policy(self) -> ApplicationPolicy:
        return UNIVERSAL_APPLICATION_POLICY

    # The tax rules of per-wallet application in the country (see AbstractPerWalletPolicy): how the lots are assigned to the wallets at the
    # switch, and how they are ordered in a wallet. None by default: a country whose application policy allows per-wallet application must
    # return its own rules (see the US plugin), and RP2 stops with an error if it doesn't, instead of applying the rules of another country.
    def get_per_wallet_policy(self) -> Optional["AbstractPerWalletPolicy"]:
        return None

    # The warning that RP2 logs when no tax time zone is configured (see Configuration.tax_timezone), or None. Without a tax time zone, the
    # date of each transaction is the date of its timestamp, in the time zone of the timestamp: a country whose tax dates are in the
    # taxpayer's time zone can warn that they may differ (see the US plugin). None by default: e.g. countries without a tax time zone setting.
    def get_missing_tax_timezone_warning(self) -> Optional[str]:
        return None

    # How the country treats the costs of an exchange whose rows are linked in the input, on the given tax date (see ExchangeCostTreatment).
    # ACQUISITION by default, as without the link: a country plugin overrides it to apply its own rules (see the US plugin).
    def get_exchange_cost_treatment(self, tax_date: date) -> ExchangeCostTreatment:  # pylint: disable=unused-argument
        return ExchangeCostTreatment.ACQUISITION

    # How the country treats the units that a broker withheld from the units received in an exchange whose rows are linked in the input, on
    # the given tax date and for the given purpose (see WithholdingTreatment). CRYPTO_FEE by default, as without the withholding: RP2 then
    # warns that the withholding has no effect. A country plugin overrides it to apply its own rules (see the US plugin).
    def get_withholding_treatment(self, tax_date: date, purpose: "WithholdingPurpose") -> WithholdingTreatment:  # pylint: disable=unused-argument
        return WithholdingTreatment.CRYPTO_FEE

    # How the country treats the fee of a transfer between the taxpayer's own wallets (see TransferFeeTreatment). Every country plugin must
    # state it: RP2 doesn't assume the treatment of another country.
    def get_transfer_fee_treatment(self) -> TransferFeeTreatment:
        raise NotImplementedError("Abstract function")


_SEE_THE_DOCUMENTATION = "see the section on country plugins in README.dev.md"


# The methods of a country plugin without arguments are checked before RP2 uses the plugin: by Configuration (also when RP2 is used as a
# library) and when RP2 starts (see country_plugin_check.check_country_plugin(), which also checks the per-wallet policy). Each must be
# implemented (every plugin implements the methods that have no default, e.g. get_transfer_fee_treatment()) and return what its documentation
# states, else RP2 stops with an error that names the method to implement or correct. Example: a plugin written for RP2 1.7.2, which doesn't
# have get_transfer_fee_treatment(), stops RP2 with "Country plugin PluginFor172 ('us') doesn't implement get_transfer_fee_treatment(), which
# every country plugin must implement (see the section on country plugins in README.dev.md)". Before (C10 of the third review of
# eprbell/rp2#155), it ran until its first transfer with a fee, then stopped with "NotImplementedError: Abstract function". The methods whose
# result depends on their arguments (e.g. the tax date) are checked where they're called (see check_plugin_result()).
def check_country_methods(country: AbstractCountry) -> None:
    period = call_plugin_method(country, "get_long_term_capital_gain_period", country.get_long_term_capital_gain_period)
    if not isinstance(period, int) or isinstance(period, bool) or period < 0:
        raise get_plugin_result_error(country, "get_long_term_capital_gain_period", period, "a number of days (an int, 0 or more)")
    methods = call_plugin_method(country, "get_accounting_methods", country.get_accounting_methods)
    if not _is_set_of_strings(methods) or not methods:
        raise get_plugin_result_error(country, "get_accounting_methods", methods, "a non-empty set of accounting method names (str)")
    method_names = cast(AbstractSet[str], methods)
    default_method = call_plugin_method(country, "get_default_accounting_method", country.get_default_accounting_method)
    if not isinstance(default_method, str) or default_method not in method_names:
        raise get_plugin_result_error(
            country, "get_default_accounting_method", default_method, f"one of the methods of get_accounting_methods() ({', '.join(sorted(method_names))})"
        )
    generators = call_plugin_method(country, "get_report_generators", country.get_report_generators)
    if not _is_set_of_strings(generators):
        raise get_plugin_result_error(country, "get_report_generators", generators, "a set of report generator names (str)")
    language = call_plugin_method(country, "get_default_generation_language", country.get_default_generation_language)
    if not isinstance(language, str):
        raise get_plugin_result_error(country, "get_default_generation_language", language, "a language code (str)")
    treatment = call_plugin_method(country, "get_transfer_fee_treatment", country.get_transfer_fee_treatment)
    check_plugin_result(treatment, TransferFeeTreatment, country, "get_transfer_fee_treatment", "a TransferFeeTreatment")
    check_plugin_result(country.get_application_policy(), ApplicationPolicy, country, "get_application_policy", "an ApplicationPolicy")
    warning: object = country.get_missing_tax_timezone_warning()
    if warning is not None and not isinstance(warning, str):
        raise get_plugin_result_error(country, "get_missing_tax_timezone_warning", warning, "None or a str")


# Calls a method of a country plugin (or of its per-wallet policy, see describe_country_plugin()) without arguments: if it isn't implemented
# (the method of the abstract class raises NotImplementedError), RP2 stops with an error that names it.
def call_plugin_method(country: AbstractCountry, method_name: str, method: Callable[[], object], where: str = "") -> object:
    try:
        return method()
    except NotImplementedError:
        raise RP2TypeError(
            f"{describe_country_plugin(country, where)} doesn't implement {method_name}(), which every "
            f"{'per-wallet policy' if where else 'country plugin'} must implement ({_SEE_THE_DOCUMENTATION})"
        ) from None


def _is_set_of_strings(value: object) -> bool:
    return isinstance(value, (set, frozenset)) and all(isinstance(element, str) for element in cast(AbstractSet[object], value))


# The description of a country plugin in the errors of its checks, or of its per-wallet policy if where names it (e.g. ", per-wallet policy
# USPerWalletPolicy"): e.g. "Country plugin US ('us')". See check_plugin_result() and country_plugin_check.check_country_plugin().
def describe_country_plugin(country: AbstractCountry, where: str = "") -> str:
    return f"Country plugin {type(country).__name__} ('{country.country_iso_code}'){where}"


# The error for a method of a country plugin (or of its per-wallet policy, see describe_country_plugin()) that returned a value of the wrong
# kind: e.g. "Country plugin US ('us'): get_transfer_fee_treatment() returned 'disposal', which isn't a TransferFeeTreatment".
def get_plugin_result_error(country: AbstractCountry, method_name: str, value: object, expected: str, where: str = "") -> RP2TypeError:
    return RP2TypeError(f"{describe_country_plugin(country, where)}: {method_name}() returned {_describe_value(value)}, which isn't {expected}")


# Checks the result of a method of a country plugin (or of its per-wallet policy) where it's called, and returns it: RP2 stops with an error
# that names the plugin and the method (see get_plugin_result_error()), instead of failing later with one that doesn't. It's for the methods
# whose result depends on their arguments (e.g. the tax date), which can't be checked once when RP2 starts, like the others (see
# country_plugin_check.check_country_plugin()). Example: a get_exchange_cost_treatment() that returns the string "disposition" instead of
# ExchangeCostTreatment.DISPOSITION stops RP2 at the first linked exchange; without the check, RP2 would treat it as ACQUISITION without a
# message (C15 of the third review of eprbell/rp2#155).
def check_plugin_result(value: object, expected_type: Type[_T], country: AbstractCountry, method_name: str, expected: str, where: str = "") -> _T:
    if not isinstance(value, expected_type):
        raise get_plugin_result_error(country, method_name, value, expected, where)
    return value


# A value in an error: its representation if it's simple (e.g. 'disposal' or None), else its class (the representation of an object can
# contain its memory address, which changes at every run).
def _describe_value(value: object) -> str:
    if value is None or isinstance(value, (bool, int, float, str, Enum, list, tuple, set, frozenset, dict)):
        return repr(value)
    return f"an object of class {type(value).__module__}.{type(value).__qualname__}"
