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

# C10 and C15 of the third review of eprbell/rp2#155: a country plugin is checked when RP2 starts, and when a Configuration is created (for the
# Python API), before it's used (see country_plugin_check.check_country_plugin()). Every method without arguments must be implemented and
# return what its documentation states, and a per-wallet policy must implement its methods and map each accounting method of the country to
# a feature-based one. The methods whose result depends on their arguments are checked where they're called. Before:
# - a plugin written for RP2 1.7.2, without get_transfer_fee_treatment(), ran until its first transfer with a fee, then stopped with
#   "NotImplementedError: Abstract function" (C10);
# - a per-wallet policy whose get_per_wallet_accounting_method() returned the configured FIFO stopped at the first per-wallet transfer with
#   "AttributeError: ... has no attribute 'sort_key'" (C15).

import os
import re
import sys
import unittest
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set, cast
from unittest.mock import patch

from per_wallet_common import _COINBASE, _CONFIGURATION_PATH, _KRAKEN, AbstractPerWalletTest, _create_configuration, _In, _Out

from rp2.abstract_accounting_method import AbstractAccountingMethod, AbstractFeatureBasedAccountingMethod
from rp2.abstract_country import AbstractCountry, TransferFeeTreatment
from rp2.account import Account
from rp2.configuration import Configuration
from rp2.country_plugin_check import check_country_plugin
from rp2.in_transaction import InTransaction
from rp2.logger import LOGGER
from rp2.opening_allocation import UnusedLot
from rp2.per_wallet_policy import AbstractPerWalletPolicy, AllocationRule
from rp2.plugin.accounting_method.fifo import AccountingMethod as AccountingMethodFIFO
from rp2.plugin.country.es import ES
from rp2.plugin.country.generic import Generic
from rp2.plugin.country.ie import IE
from rp2.plugin.country.jp import JP
from rp2.plugin.country.us import US, USPerWalletPolicy
from rp2.rp2_decimal import RP2Decimal
from rp2.rp2_error import RP2TypeError
from rp2.rp2_main import rp2_main
from rp2.tax_engine import compute_tax, compute_tax_per_wallet
from rp2.unused_basis_allocator import UnusedBasisAllocator

_SEE_THE_DOCUMENTATION = "(see the section on country plugins in README.dev.md)"


# A plugin written for RP2 1.7.2: it implements the methods that RP2 1.7.2 required, but not get_transfer_fee_treatment().
class _PluginFor172(AbstractCountry):  # pylint: disable=abstract-method
    def __init__(self) -> None:
        super().__init__("us", "USD")

    def get_long_term_capital_gain_period(self) -> int:
        return 365

    def get_default_accounting_method(self) -> str:
        return "fifo"

    def get_accounting_methods(self) -> Set[str]:
        return {"fifo"}

    def get_report_generators(self) -> Set[str]:
        return {"open_positions", "rp2_full_report"}

    def get_default_generation_language(self) -> str:
        return "en"


# Plugins like the US one, with a result of the wrong kind.
class _FeeTreatmentAsString(US):
    def get_transfer_fee_treatment(self) -> TransferFeeTreatment:
        return cast(TransferFeeTreatment, "disposal")


class _PeriodAsString(US):
    def get_long_term_capital_gain_period(self) -> int:
        return cast(int, "365")


class _DefaultMethodNotAccepted(US):
    def get_default_accounting_method(self) -> str:
        return "average"


class _LongTermAsString(US):
    def is_long_term_capital_gain(self, acquisition_timestamp: datetime, disposal_timestamp: datetime) -> bool:
        return cast(bool, "yes")


# The US plugin with the given per-wallet policy.
class _USWithPolicy(US):
    def __init__(self, policy: AbstractPerWalletPolicy) -> None:
        super().__init__()
        self.__policy = policy

    def get_per_wallet_policy(self) -> Optional[AbstractPerWalletPolicy]:
        return self.__policy


# The review's example of C15: the per-wallet method is the configured method itself, which for FIFO isn't feature-based.
class _ConfiguredMethodPolicy(USPerWalletPolicy):
    def get_per_wallet_accounting_method(self, accounting_method: AbstractAccountingMethod) -> AbstractFeatureBasedAccountingMethod:
        return cast(AbstractFeatureBasedAccountingMethod, accounting_method)


class _PolicyWithoutAllocationRule(AbstractPerWalletPolicy):  # pylint: disable=abstract-method
    def get_per_wallet_accounting_method(self, accounting_method: AbstractAccountingMethod) -> AbstractFeatureBasedAccountingMethod:
        return USPerWalletPolicy().get_per_wallet_accounting_method(accounting_method)


# The rule of the US, with the allocation method by name ("fifo") instead of an AbstractAccountingMethod.
class _AllocationMethodByName(USPerWalletPolicy):
    def get_allocation_rule(
        self,
        asset: str,
        switch_timestamp: datetime,
        funded_account_2_balance: Dict[Account, RP2Decimal],
        allocation_method: Optional[AbstractAccountingMethod],
        wallet_order: List[Account],
    ) -> AllocationRule:
        rule = super().get_allocation_rule(asset, switch_timestamp, funded_account_2_balance, allocation_method, wallet_order)
        return rule._replace(allocation_method=cast(AbstractAccountingMethod, "fifo"))


class TestCountryPluginCheck(AbstractPerWalletTest):
    # The built-in plugins pass the check, and a configuration can be created with each of them.
    def test_built_in_plugins(self) -> None:
        generic_environment: Dict[str, str] = {"CURRENCY_CODE": "eur", "LONG_TERM_CAPITAL_GAINS": "365"}
        with patch.dict(os.environ, generic_environment):
            countries: List[AbstractCountry] = [US(), ES(), IE(), JP(), Generic()]
        for country in countries:
            with self.subTest(country=country.country_iso_code):
                check_country_plugin(country)
                Configuration(_CONFIGURATION_PATH, country)

    # The review's example of C10: a plugin written for RP2 1.7.2 is rejected when RP2 starts, before the command line is read: RP2 logs the
    # error and exits with 1. Creating a configuration with it (the Python API) raises the same error.
    def test_plugin_without_a_required_method(self) -> None:
        error = (
            "Country plugin _PluginFor172 ('us') doesn't implement get_transfer_fee_treatment(), which every country plugin must implement "
            f"{_SEE_THE_DOCUMENTATION}"
        )
        with patch.object(sys, "argv", ["rp2_test"]), self.assertLogs(LOGGER, level="ERROR") as log, self.assertRaises(SystemExit) as exit_info:
            rp2_main(_PluginFor172())
        self.assertEqual(exit_info.exception.code, 1)
        want_log: List[str] = [f"ERROR:rp2:{error}"]
        self.assertEqual(log.output, want_log)
        with self.assertRaisesRegex(RP2TypeError, f"^{re.escape(error)}$"):
            Configuration(_CONFIGURATION_PATH, _PluginFor172())

    # Results of the wrong kind are rejected when RP2 starts (see check_country_plugin()) and when a configuration is created, with the method
    # and what it should return.
    def test_results_of_the_wrong_kind(self) -> None:
        us_methods = ", ".join(sorted(US().get_accounting_methods()))
        for country, error in [
            (
                _FeeTreatmentAsString(),
                "Country plugin _FeeTreatmentAsString ('us'): get_transfer_fee_treatment() returned 'disposal', which isn't a TransferFeeTreatment",
            ),
            (
                _PeriodAsString(),
                "Country plugin _PeriodAsString ('us'): get_long_term_capital_gain_period() returned '365', which isn't a number of days (an int, 0 or more)",
            ),
            (
                _DefaultMethodNotAccepted(),
                f"Country plugin _DefaultMethodNotAccepted ('us'): get_default_accounting_method() returned 'average', which isn't one of the methods of "
                f"get_accounting_methods() ({us_methods})",
            ),
        ]:
            with self.subTest(country=type(country).__name__):
                with self.assertRaisesRegex(RP2TypeError, f"^{re.escape(error)}$"):
                    check_country_plugin(country)
                with self.assertRaisesRegex(RP2TypeError, f"^{re.escape(error)}$"):
                    Configuration(_CONFIGURATION_PATH, country)

    # A per-wallet policy that isn't valid is rejected when RP2 starts (see check_country_plugin()) and, for the Python API, at the start of the
    # per-wallet computation, before computing anything (here with a purchase in 2025): the review's example of C15 (the configured FIFO as
    # per-wallet method), and a policy without get_allocation_rule().
    def test_per_wallet_policy_of_the_wrong_kind(self) -> None:
        for policy, error in [
            (
                _ConfiguredMethodPolicy(),
                "Country plugin _USWithPolicy ('us'), per-wallet policy _ConfiguredMethodPolicy: get_per_wallet_accounting_method() returned an object of "
                "class rp2.plugin.accounting_method.fifo.AccountingMethod, which isn't a feature-based accounting method "
                "(AbstractFeatureBasedAccountingMethod) for fifo",
            ),
            (
                _PolicyWithoutAllocationRule(),
                "Country plugin _USWithPolicy ('us'), per-wallet policy _PolicyWithoutAllocationRule doesn't implement get_allocation_rule(), which every "
                f"per-wallet policy must implement {_SEE_THE_DOCUMENTATION}",
            ),
        ]:
            country = _USWithPolicy(policy)
            with self.subTest(policy=type(policy).__name__):
                with self.assertRaisesRegex(RP2TypeError, f"^{re.escape(error)}$"):
                    check_country_plugin(country)
                configuration = _create_configuration(country=country)
                transactions: List[object] = [_In("b1", "2025-01-10T12:00:00+00:00", "Coinbase", "Buy", "100", "1")]
                input_data = self._create_input_data(configuration, transactions)
                with self.assertRaisesRegex(RP2TypeError, f"^{re.escape(error)}$"):
                    compute_tax_per_wallet(configuration, self._create_accounting_engine(None), input_data)

    # A result that depends on the arguments is checked where it's called: is_long_term_capital_gain() when a gain or loss is classified (here
    # when the computation adds up the gains of each year), with a purchase and a sale of 1 B1.
    def test_long_term_classification_of_the_wrong_kind(self) -> None:
        configuration = Configuration(_CONFIGURATION_PATH, _LongTermAsString())
        transactions: List[object] = [
            _In("b1", "2024-01-10T12:00:00+00:00", "Coinbase", "Buy", "100", "1"),
            _Out("s1", "2024-03-10T12:00:00+00:00", "Coinbase", "150", "1"),
        ]
        error = "Country plugin _LongTermAsString ('us'): is_long_term_capital_gain() returned 'yes', which isn't a bool"
        with self.assertRaisesRegex(RP2TypeError, f"^{re.escape(error)}$"):
            compute_tax(configuration, self._create_accounting_engine(None), self._create_input_data(configuration, transactions))

    # The rule of the switch depends on the wallets that hold units then, so it's checked at the switch: Coinbase and Kraken hold 10 and 5
    # B1 of a lot of 15 B1, and the policy returns the allocation method by name.
    def test_allocation_rule_of_the_wrong_kind(self) -> None:
        configuration = Configuration(_CONFIGURATION_PATH, _USWithPolicy(_AllocationMethodByName()))
        lot = InTransaction(
            configuration, "2024-01-10T12:00:00+00:00", "B1", "Coinbase", "Bob", "Buy", RP2Decimal("110"), RP2Decimal("15"), row=1, unique_id="1"
        )
        allocator = UnusedBasisAllocator(
            configuration,
            "B1",
            datetime(2025, 1, 1, tzinfo=timezone.utc),
            [UnusedLot(lot, RP2Decimal("15"))],
            {_COINBASE: RP2Decimal("10"), _KRAKEN: RP2Decimal("5")},
            AccountingMethodFIFO(),
            [_COINBASE, _KRAKEN],
        )
        error = (
            "Country plugin _USWithPolicy ('us'), per-wallet policy _AllocationMethodByName: get_allocation_rule() returned 'fifo', which isn't an "
            "AbstractAccountingMethod (allocation_method of the AllocationRule)"
        )
        with self.assertRaisesRegex(RP2TypeError, f"^{re.escape(error)}$"):
            allocator.allocate()


if __name__ == "__main__":
    unittest.main()
