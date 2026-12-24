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

from functools import partial

from rp2.abstract_accounting_method import AbstractFeatureBasedAccountingMethod
from rp2.abstract_country import AbstractCountry, call_plugin_method, check_country_methods, check_plugin_result, describe_country_plugin
from rp2.accounting_method_loader import load_accounting_method
from rp2.per_wallet_policy import AbstractPerWalletPolicy, get_per_wallet_policy
from rp2.rp2_error import RP2TypeError, RP2ValueError


# The whole country plugin is checked when RP2 starts (see rp2_main.py: before the command line is parsed, with the plugin's defaults): its
# methods without arguments (see abstract_country.check_country_methods(), which Configuration also calls) and its per-wallet policy, if any
# (see check_per_wallet_policy()). A plugin that allows per-wallet application without a per-wallet policy passes: it can still compute
# reports that end before the switch, and a report that reaches the switch stops with an error that says so (see
# per_wallet_policy.get_per_wallet_policy()).
def check_country_plugin(country: AbstractCountry) -> None:
    check_country_methods(country)
    per_wallet_policy: object = country.get_per_wallet_policy()
    if per_wallet_policy is not None:
        check_per_wallet_policy(country)


# The per-wallet policy of the country is checked before per-wallet application uses it: when RP2 starts, and at the start of the per-wallet
# computation (see tax_engine.compute_tax_per_wallet(), for the Python API). It must implement get_allocation_rule() (whose result is
# checked at the switch: see per_wallet_policy.get_policy_allocation_rule()), and its get_per_wallet_accounting_method() must map each
# accounting method of the country to a feature-based one, which orders the lots of a wallet. Example: a policy that returns the configured
# FIFO, which isn't feature-based, stops RP2 with "Country plugin US ('us'), per-wallet policy WrongPolicy: get_per_wallet_accounting_method()
# returned an object of class rp2.plugin.accounting_method.fifo.AccountingMethod, which isn't a feature-based accounting method
# (AbstractFeatureBasedAccountingMethod) for fifo". Before (C15 of the third review of eprbell/rp2#155), it stopped at the first per-wallet
# transfer with "AttributeError: ... has no attribute 'sort_key'".
def check_per_wallet_policy(country: AbstractCountry) -> None:
    policy = get_per_wallet_policy(country)
    where = f", per-wallet policy {type(policy).__name__}"
    if type(policy).get_allocation_rule is AbstractPerWalletPolicy.get_allocation_rule:
        raise RP2TypeError(
            f"{describe_country_plugin(country, where)} doesn't implement get_allocation_rule(), which every per-wallet policy must implement "
            "(see the section on country plugins in README.dev.md)"
        )
    for method_name in sorted(country.get_accounting_methods()):
        try:
            method = load_accounting_method(method_name)
        except (RP2TypeError, RP2ValueError) as exc:
            raise RP2TypeError(
                f"{describe_country_plugin(country)}: get_accounting_methods() returned '{method_name}', which isn't an accounting method: {exc}"
            ) from exc
        per_wallet_method = call_plugin_method(country, "get_per_wallet_accounting_method", partial(policy.get_per_wallet_accounting_method, method), where)
        check_plugin_result(
            per_wallet_method,
            AbstractFeatureBasedAccountingMethod,
            country,
            "get_per_wallet_accounting_method",
            f"a feature-based accounting method (AbstractFeatureBasedAccountingMethod) for {method_name}",
            where,
        )
