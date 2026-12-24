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

# The country boundary of the second review of eprbell/rp2#155 (FU-1, with R01 and R13): the tax rules of per-wallet application come from
# the country plugin (AbstractCountry.get_per_wallet_policy()), not from shared code, so a country doesn't get the US rules by allowing
# per-wallet application. A test country, which allows per-wallet application from 2025 like the US, shows it:
# - without per-wallet rules, RP2 stops with an error instead of applying the US ones;
# - with its own rules, they apply instead of the US ones. Here, when no allocation rule is configured, the unused lots are allocated with FIFO
#   to the wallets in name order, however many wallets hold units (the US needs a configured rule when more than one does: Rev. Proc. 2024-28),
#   and FIFO in a wallet takes the lot that arrived first (the US takes the lot acquired first: Treas. Reg. §1.1012-1(j)).

import os
import unittest
from datetime import date, datetime
from typing import Dict, List, Optional, Set, cast
from unittest.mock import patch

from per_wallet_common import _COINBASE, _KRAKEN, AbstractPerWalletTest, _allocation_config, _create_configuration, _In, _Intra, _Out

from rp2.abstract_accounting_method import AbstractAccountingMethod, AbstractFeatureBasedAccountingMethod, AcquiredLotSortKey
from rp2.abstract_country import AbstractCountry, TransferFeeTreatment
from rp2.account import Account
from rp2.application_policy import ApplicationMode, ApplicationPeriod, ApplicationPolicy
from rp2.computed_data import ComputedData
from rp2.gain_loss import GainLoss
from rp2.in_transaction import InTransaction
from rp2.intra_transaction import IntraTransaction
from rp2.per_wallet_policy import AbstractPerWalletPolicy, AllocationRule, get_per_wallet_policy
from rp2.plugin.accounting_method.fifo import AccountingMethod as AccountingMethodFIFO
from rp2.plugin.country.es import ES
from rp2.plugin.country.generic import Generic
from rp2.plugin.country.ie import IE
from rp2.plugin.country.jp import JP
from rp2.plugin.country.us import US
from rp2.rp2_decimal import ZERO, RP2Decimal
from rp2.rp2_error import RP2TypeError, RP2ValueError
from rp2.tax_engine import compute_tax_per_wallet


# FIFO by arrival in the wallet: the lot that arrived first, then the one with the lowest row.
class _ArrivalFifo(AbstractFeatureBasedAccountingMethod):
    def sort_key(self, lot: InTransaction) -> AcquiredLotSortKey:
        return AcquiredLotSortKey(ZERO, lot.timestamp.timestamp(), lot.row)

    @property
    def name(self) -> str:
        return "fifo"


# Per-wallet rules that differ from the US ones (see the comment at the top).
class _TestPerWalletPolicy(AbstractPerWalletPolicy):
    def get_allocation_rule(
        self,
        asset: str,
        switch_timestamp: datetime,
        funded_account_2_balance: Dict[Account, RP2Decimal],
        allocation_method: Optional[AbstractAccountingMethod],
        wallet_order: List[Account],
    ) -> AllocationRule:
        if allocation_method is None or not wallet_order:
            return AllocationRule(AccountingMethodFIFO(), list(funded_account_2_balance), True)
        return AllocationRule(allocation_method, wallet_order, False)

    def get_per_wallet_accounting_method(self, accounting_method: AbstractAccountingMethod) -> AbstractFeatureBasedAccountingMethod:
        if not isinstance(accounting_method, AccountingMethodFIFO):
            raise RP2ValueError(f"Unsupported accounting method: {accounting_method}")
        return _ArrivalFifo()


# A country that allows per-wallet application from 2025, like the US, with the given per-wallet rules (None: none). Its ISO code is the one of
# Antarctica, which has no RP2 plugin.
class _TestCountry(AbstractCountry):
    def __init__(self, per_wallet_policy: Optional[object]) -> None:
        super().__init__("aq", "eur")
        self.__per_wallet_policy = per_wallet_policy

    def get_long_term_capital_gain_period(self) -> int:
        return 365

    def get_default_accounting_method(self) -> str:
        return "fifo"

    def get_accounting_methods(self) -> Set[str]:
        return {"fifo"}

    def get_report_generators(self) -> Set[str]:
        return {"rp2_full_report"}

    def get_default_generation_language(self) -> str:
        return "en"

    def get_transfer_fee_treatment(self) -> TransferFeeTreatment:
        return TransferFeeTreatment.DISPOSAL

    def get_application_policy(self) -> ApplicationPolicy:
        return ApplicationPolicy(
            [
                ApplicationPeriod(1, frozenset({ApplicationMode.UNIVERSAL}), ApplicationMode.UNIVERSAL),
                ApplicationPeriod(2025, frozenset({ApplicationMode.PER_WALLET}), ApplicationMode.PER_WALLET),
            ]
        )

    def get_per_wallet_policy(self) -> Optional[AbstractPerWalletPolicy]:
        return cast(Optional[AbstractPerWalletPolicy], self.__per_wallet_policy)


# The original lot and the cost basis of each piece that the taxable event took, in order.
def _takes(computed_data: ComputedData, taxable_event: str) -> List[List[str]]:
    result: List[List[str]] = []
    for entry in computed_data.gain_loss_set:
        gain_loss = cast(GainLoss, entry)
        if gain_loss.taxable_event.unique_id == taxable_event and gain_loss.acquired_lot is not None:
            result.append([gain_loss.acquired_lot.original_lot.unique_id, f"{gain_loss.fiat_cost_basis:.2f}"])
    return result


class TestCountryPolicy(AbstractPerWalletTest):
    # Without per-wallet rules, a computation that reaches 2025 stops before computing anything, and the configuration can't contain the
    # allocation fields. A report that ends before the switch doesn't need the rules.
    def test_country_without_per_wallet_rules(self) -> None:
        country = _TestCountry(None)
        transactions: List[object] = [
            _In("A", "2024-01-02T00:00:00+00:00", "Coinbase", "Buy", "100", "1"),
            _Out("S", "2025-03-01T00:00:00+00:00", "Coinbase", "200", "1"),
        ]
        configuration = _create_configuration(country=country)
        with self.assertRaisesRegex(RP2ValueError, "^Country 'aq' doesn't define the rules of per-wallet application"):
            compute_tax_per_wallet(configuration, self._create_accounting_engine(None), self._create_input_data(configuration, transactions))
        with self.assertRaisesRegex(
            RP2ValueError,
            "invalid field 'unused_basis_allocation_method' in section 'country.aq': country 'aq' doesn't define the rules of per-wallet application",
        ):
            _create_configuration(_allocation_config((_COINBASE,), "fifo"), country=country)
        configuration_2024 = _create_configuration(country=country, to_date=date(2024, 12, 31))
        input_data_2024 = self._create_input_data(configuration_2024, transactions)
        computed_data = compute_tax_per_wallet(configuration_2024, self._create_accounting_engine(None), input_data_2024)
        self.assertIsNone(computed_data.opening_allocation)
        # A plugin that returns something else than per-wallet rules is reported too.
        with self.assertRaisesRegex(RP2TypeError, "get_per_wallet_policy\\(\\) returned .* which isn't an AbstractPerWalletPolicy"):
            get_per_wallet_policy(_TestCountry("rules"))

    # Kraken buys A (row 1) and Coinbase buys B (row 2) in 2024, and Kraken sells 1 coin in 2025: two wallets hold coins at the switch and no
    # allocation rule is configured. The US needs a configured rule and stops. The test country allocates with FIFO to the wallets in name
    # order: Coinbase gets A (acquired first) and Kraken gets B, which it then sells.
    def test_own_allocation_rule(self) -> None:
        transactions: List[object] = [
            _In("A", "2024-01-02T00:00:00+00:00", "Kraken", "Buy", "100", "1"),
            _In("B", "2024-01-03T00:00:00+00:00", "Coinbase", "Buy", "200", "1"),
            _Out("S", "2025-03-01T00:00:00+00:00", "Kraken", "300", "1"),
        ]
        us_configuration = _create_configuration(country=US())
        with self.assertRaisesRegex(
            RP2ValueError, r"Unused basis allocation is needed at .* \(2 wallets hold B1 funds: 1 in Coinbase/Bob, 1 in Kraken/Bob\).*Rev\. Proc\. 2024-28"
        ):
            compute_tax_per_wallet(us_configuration, self._create_accounting_engine(None), self._create_input_data(us_configuration, transactions))
        configuration = _create_configuration(country=_TestCountry(_TestPerWalletPolicy()))
        computed_data = compute_tax_per_wallet(configuration, self._create_accounting_engine(None), self._create_input_data(configuration, transactions))
        allocation = computed_data.opening_allocation
        assert allocation is not None
        self.assertTrue(allocation.is_automatic)
        allocated: Dict[str, List[str]] = {
            account.exchange: [lot.original_lot.unique_id for lot in allocation.get_allocated_lots(account)] for account in (_COINBASE, _KRAKEN)
        }
        want_allocated: Dict[str, List[str]] = {"Coinbase": ["A"], "Kraken": ["B"]}
        self.assertEqual(allocated, want_allocated)
        want_takes: List[List[str]] = [["B", "200.00"]]
        self.assertEqual(_takes(computed_data, "S"), want_takes)

    # The errors about the allocation rule show what each wallet holds, so that a tiny remainder in an old wallet is easy to see. Kraken buys
    # 1 coin in 2024 and sends all but 0.00000000001 to Coinbase: the US needs a rule for the two wallets, and a rule whose order has only
    # Coinbase leaves Kraken out.
    def test_allocation_rule_errors_show_the_balances(self) -> None:
        transactions: List[object] = [
            _In("A", "2024-01-02T00:00:00+00:00", "Kraken", "Buy", "100", "1"),
            _Intra("T", "2024-02-01T00:00:00+00:00", "Kraken", "Coinbase", "100", "0.99999999999", "0.99999999999"),
            _Out("S", "2025-03-01T00:00:00+00:00", "Coinbase", "300", "0.5"),
        ]
        for name, configuration, want_error in (
            ("no rule", _create_configuration(country=US()), r"\(2 wallets hold B1 funds: 0\.99999999999 in Coinbase/Bob, 0\.00000000001 in Kraken/Bob\)"),
            (
                "a wallet missing from the order",
                _create_configuration(_allocation_config((_COINBASE,)), country=US()),
                r"Wallets holding B1 funds .* missing from 'unused_basis_allocation_wallet_order': 0\.00000000001 in Kraken/Bob$",
            ),
        ):
            with self.subTest(name=name):
                with self.assertRaisesRegex(RP2ValueError, want_error):
                    compute_tax_per_wallet(configuration, self._create_accounting_engine(None), self._create_input_data(configuration, transactions))

    # In 2025 Kraken buys B on January 1st and Coinbase buys A on January 2nd, then Kraken sends B to Coinbase on February 1st and Coinbase
    # sells 1 coin. With FIFO the US sells B, acquired first, and the test country sells A, which arrived first.
    def test_own_order_inside_a_wallet(self) -> None:
        transactions: List[object] = [
            _In("B", "2025-01-01T00:00:00+00:00", "Kraken", "Buy", "200", "1"),
            _In("A", "2025-01-02T00:00:00+00:00", "Coinbase", "Buy", "100", "1"),
            _Intra("T", "2025-02-01T00:00:00+00:00", "Kraken", "Coinbase", "150", "1", "1"),
            _Out("S", "2025-03-01T00:00:00+00:00", "Coinbase", "300", "1"),
        ]
        for country, want in ((US(), [["B", "200.00"]]), (_TestCountry(_TestPerWalletPolicy()), [["A", "100.00"]])):
            with self.subTest(country=country.country_iso_code):
                configuration = _create_configuration(country=country)
                input_data = self._create_input_data(configuration, transactions)
                computed_data = compute_tax_per_wallet(configuration, self._create_accounting_engine(None), input_data)
                want_takes: List[List[str]] = want
                self.assertEqual(_takes(computed_data, "S"), want_takes)

    # Every country plugin states how it treats the fee of a transfer between the taxpayer's own wallets, and shared code asks it. The five
    # built-in plugins state DISPOSAL, the treatment of every country in RP2 1.7.2, each in its own class, and so does the test country: its
    # transfers with a fee are taxable. A transfer without a fee is never taxable, whatever the country. A plugin that doesn't state it is
    # rejected when RP2 starts (see test_country_plugin_check.py): before C10 of the third review of eprbell/rp2#155, it ran until its first
    # transfer with a fee, which raised NotImplementedError.
    def test_transfer_fee_treatment(self) -> None:
        generic_environment: Dict[str, str] = {"CURRENCY_CODE": "eur", "LONG_TERM_CAPITAL_GAINS": "365"}
        with patch.dict(os.environ, generic_environment):
            countries: List[AbstractCountry] = [US(), ES(), IE(), JP(), Generic()]
        for country in countries:
            with self.subTest(country=country.country_iso_code):
                self.assertIsNot(type(country).get_transfer_fee_treatment, AbstractCountry.get_transfer_fee_treatment)
                self.assertIs(country.get_transfer_fee_treatment(), TransferFeeTreatment.DISPOSAL)
        configuration = _create_configuration(country=_TestCountry(None))

        def transfer(crypto_received: str) -> IntraTransaction:
            return IntraTransaction(
                configuration,
                "2024-02-01T00:00:00+00:00",
                "B1",
                "Coinbase",
                "Bob",
                "Kraken",
                "Bob",
                RP2Decimal("100"),
                RP2Decimal("1"),
                RP2Decimal(crypto_received),
            )

        self.assertTrue(transfer("0.9").is_taxable())
        self.assertFalse(transfer("1").is_taxable())


if __name__ == "__main__":
    unittest.main()
