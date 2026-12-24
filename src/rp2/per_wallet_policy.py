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

from datetime import datetime
from typing import Dict, List, NamedTuple, Optional, cast

from rp2.abstract_accounting_method import AbstractAccountingMethod, AbstractFeatureBasedAccountingMethod
from rp2.abstract_country import AbstractCountry, check_plugin_result, get_plugin_result_error
from rp2.account import Account
from rp2.rp2_decimal import RP2Decimal
from rp2.rp2_error import RP2TypeError, RP2ValueError


# The rule that assigns the lots not yet used at the switch to the wallets: the lots are sorted with allocation_method and the wallets are
# filled in wallet_order, each up to the units it holds then (see UnusedBasisAllocator). is_automatic is True if the country chose the rule
# because none was needed or configured (e.g. in the US, when only one wallet holds units).
class AllocationRule(NamedTuple):
    allocation_method: AbstractAccountingMethod
    wallet_order: List[Account]
    is_automatic: bool


# The tax rules of per-wallet application that a country chooses: shared code supplies the mechanics (lot matching, the allocation of the
# lots to the wallets at the switch, the reports) and asks the country for its rules. A country whose application policy allows per-wallet
# application returns one from AbstractCountry.get_per_wallet_policy() (see the US plugin): RP2 doesn't apply per-wallet application
# without it, so a country doesn't get the rules of another country by allowing per-wallet application. Each method is one rule:
class AbstractPerWalletPolicy:
    # The rule of the switch: how the lots not yet used are assigned to the wallets that hold units (funded_account_2_balance: the wallets,
    # sorted by name, with the units that each holds), given the rule configured for the asset (allocation_method and wallet_order: None and
    # empty if not configured). The country validates the configured rule and words the errors (e.g. with its legal references, and with the
    # balances: see describe_balances()). Example (US): with one wallet all the lots go to it, with more the configured rule is required.
    def get_allocation_rule(
        self,
        asset: str,
        switch_timestamp: datetime,
        funded_account_2_balance: Dict[Account, RP2Decimal],
        allocation_method: Optional[AbstractAccountingMethod],
        wallet_order: List[Account],
    ) -> AllocationRule:
        raise NotImplementedError("Abstract function")

    # The method that orders the lots inside a wallet, for a configured accounting method. Example (US): FIFO orders them by the acquisition
    # date of their original lot, not by the date they arrived in the wallet (see get_acquisition_date_accounting_method()).
    def get_per_wallet_accounting_method(self, accounting_method: AbstractAccountingMethod) -> AbstractFeatureBasedAccountingMethod:
        raise NotImplementedError("Abstract function")


# The per-wallet rules of the country: an error if it doesn't define them, rather than the rules of another country.
def get_per_wallet_policy(country: AbstractCountry) -> AbstractPerWalletPolicy:
    policy = country.get_per_wallet_policy()
    if policy is None:
        raise RP2ValueError(
            f"Country '{country.country_iso_code}' doesn't define the rules of per-wallet application (how the lots are assigned to the "
            "wallets at the switch, and how they are ordered in a wallet): its plugin must return them from get_per_wallet_policy()"
        )
    if not isinstance(policy, AbstractPerWalletPolicy):
        raise RP2TypeError(f"Country '{country.country_iso_code}': get_per_wallet_policy() returned {policy}, which isn't an AbstractPerWalletPolicy")
    return policy


# The method that orders the lots of a wallet for accounting_method, from the per-wallet policy of the country, checked where it's used: it
# must be feature-based (see AbstractPerWalletPolicy.get_per_wallet_accounting_method()). The methods of the country are checked when RP2
# starts (see country_plugin_check.check_country_plugin()): this catches a policy whose result also depends on the method object.
def get_policy_accounting_method(
    country: AbstractCountry, policy: AbstractPerWalletPolicy, accounting_method: AbstractAccountingMethod
) -> AbstractFeatureBasedAccountingMethod:
    return check_plugin_result(
        policy.get_per_wallet_accounting_method(accounting_method),
        AbstractFeatureBasedAccountingMethod,
        country,
        "get_per_wallet_accounting_method",
        f"a feature-based accounting method (AbstractFeatureBasedAccountingMethod) for {accounting_method.name}",
        _describe_policy(policy),
    )


# The rule of the switch, from the per-wallet policy of the country (see AbstractPerWalletPolicy.get_allocation_rule()), checked where it's
# used: it depends on the wallets at the switch, so it can't be checked when RP2 starts. Example: a policy that returns the allocation method
# by name ("fifo") instead of an AbstractAccountingMethod stops RP2 with an error that names get_allocation_rule(), instead of failing later
# in the allocation (C15 of the third review of eprbell/rp2#155).
def get_policy_allocation_rule(
    country: AbstractCountry,
    policy: AbstractPerWalletPolicy,
    asset: str,
    switch_timestamp: datetime,
    funded_account_2_balance: Dict[Account, RP2Decimal],
    allocation_method: Optional[AbstractAccountingMethod],
    wallet_order: List[Account],
) -> AllocationRule:
    where = _describe_policy(policy)
    rule = check_plugin_result(
        policy.get_allocation_rule(asset, switch_timestamp, funded_account_2_balance, allocation_method, wallet_order),
        AllocationRule,
        country,
        "get_allocation_rule",
        "an AllocationRule",
        where,
    )
    rule_method: object = rule.allocation_method
    check_plugin_result(
        rule_method, AbstractAccountingMethod, country, "get_allocation_rule", "an AbstractAccountingMethod (allocation_method of the AllocationRule)", where
    )
    rule_wallet_order: object = rule.wallet_order
    if not isinstance(rule_wallet_order, list) or not all(isinstance(account, Account) for account in cast(List[object], rule_wallet_order)):
        raise get_plugin_result_error(country, "get_allocation_rule", rule_wallet_order, "a list of Account (wallet_order of the AllocationRule)", where)
    check_plugin_result(rule.is_automatic, bool, country, "get_allocation_rule", "a bool (is_automatic of the AllocationRule)", where)
    return rule


# The units that each wallet holds, as text for an error. Example: "1.5 in Coinbase/Bob, 0.00000000001 in Kraken/Bob": the user sees that
# Kraken holds only a tiny remainder.
def describe_balances(account_2_balance: Dict[Account, RP2Decimal]) -> str:
    return ", ".join(f"{balance.normalize():f} in {account.exchange}/{account.holder}" for account, balance in account_2_balance.items())


def _describe_policy(policy: AbstractPerWalletPolicy) -> str:
    return f", per-wallet policy {type(policy).__name__}"
