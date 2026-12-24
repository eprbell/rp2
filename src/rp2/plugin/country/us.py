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


from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Set

from dateutil.relativedelta import relativedelta

from rp2.abstract_accounting_method import AbstractAccountingMethod, AbstractFeatureBasedAccountingMethod
from rp2.abstract_country import AbstractCountry, ExchangeCostTreatment, TransferFeeTreatment, WithholdingTreatment
from rp2.account import Account
from rp2.application_policy import ApplicationMode, ApplicationPeriod, ApplicationPolicy
from rp2.entry_types import WithholdingPurpose
from rp2.per_wallet_accounting_method import get_acquisition_date_accounting_method
from rp2.per_wallet_policy import AbstractPerWalletPolicy, AllocationRule, describe_balances
from rp2.plugin.accounting_method.fifo import AccountingMethod as AccountingMethodFIFO
from rp2.rp2_decimal import RP2Decimal
from rp2.rp2_error import RP2ValueError
from rp2.rp2_main import rp2_main

# Universal application until 2024, per-wallet application from 2025 (see US.get_application_policy()).
_US_APPLICATION_POLICY = ApplicationPolicy(
    [
        ApplicationPeriod(1, frozenset({ApplicationMode.UNIVERSAL}), ApplicationMode.UNIVERSAL),
        ApplicationPeriod(2025, frozenset({ApplicationMode.PER_WALLET}), ApplicationMode.PER_WALLET),
    ]
)


# The US rules of per-wallet application (from 2025, see US.get_application_policy()):
# - at the switch, the "global allocation" of Rev. Proc. 2024-28 (section 5.02(2)(b)): a rule that sorts the unused basis with an
#   accounting method and assigns it to the wallets in a given order. The taxpayer must have recorded the rule before January 1, 2025
#   (section 5.02(5)(a)), so when more than one wallet holds units RP2 needs it in the configuration (unused_basis_allocation_method and
#   unused_basis_allocation_wallet_order). When only one wallet holds units there's nothing to choose: all the lots go to it;
# - in a wallet, lots are ordered by the acquisition date of their original lot: Treas. Reg. §1.1012-1(j)(1) and (j)(3)(i) disregard the
#   date units were transferred into the wallet (see get_acquisition_date_accounting_method()).
class USPerWalletPolicy(AbstractPerWalletPolicy):
    def get_allocation_rule(
        self,
        asset: str,
        switch_timestamp: datetime,
        funded_account_2_balance: Dict[Account, RP2Decimal],
        allocation_method: Optional[AbstractAccountingMethod],
        wallet_order: List[Account],
    ) -> AllocationRule:
        if len(funded_account_2_balance) == 1:
            return AllocationRule(allocation_method or AccountingMethodFIFO(), list(funded_account_2_balance), True)
        if allocation_method is None or not wallet_order:
            raise RP2ValueError(
                f"Unused basis allocation is needed at {switch_timestamp} ({len(funded_account_2_balance)} wallets hold {asset} funds: "
                f"{describe_balances(funded_account_2_balance)}), but the 'unused_basis_allocation_method' and "
                "'unused_basis_allocation_wallet_order' fields are not defined in the country.us section of the configuration file: the "
                "global allocation of Rev. Proc. 2024-28 needs a rule recorded before January 1, 2025"
            )
        return AllocationRule(allocation_method, wallet_order, False)

    def get_per_wallet_accounting_method(self, accounting_method: AbstractAccountingMethod) -> AbstractFeatureBasedAccountingMethod:
        return get_acquisition_date_accounting_method(accounting_method)


_US_PER_WALLET_POLICY = USPerWalletPolicy()


# US-specific class
class US(AbstractCountry):
    def __init__(self) -> None:
        super().__init__("us", "usd")

    # Measured in days
    def get_long_term_capital_gain_period(self) -> int:
        return 365

    # IRC §1222: long-term means held "more than 1 year". IRS Publication 544 ("Holding period"): "start counting on the day following
    # the day you acquired the property. The day you disposed of the property is part of your holding period". So the holding period
    # is measured in calendar dates, not in days: it's long-term if the disposal date is after the first anniversary of the acquisition
    # date (e.g. bought 2023-03-01: long-term from 2024-03-02, even though 2024-03-01 is already 366 days later because of February 29th).
    # A purchase on February 29th has its anniversary on February 28th of the next year, so it's long-term from March 1st. The dates are tax
    # dates (the timestamps are in the tax time zone, see Configuration.tax_timezone), the same used for tax years. RP2 1.7.2 counted 365 days
    # instead (see CHANGELOG.md and test_holding_period.py).
    #
    # A purchase on the last day of a month is counted in whole calendar months, whatever their length, so its year ends on the last day of
    # that month a year later. That differs from the anniversary only for February 28th before a leap year: bought 2023-02-28, the year is
    # March 2023 to February 2024, so 2024-02-29 is still short-term, and it's long-term from 2024-03-01.
    #
    # Not settled (R15 of the review of eprbell/rp2#155, FU-8): that's how Rev. Rul. 66-7 and Caspe v. United States (694 F.2d 1116, 8th Cir.
    # 1982) count, but they are about the six-month period of their time, and no source found covers this case with the one-year period (see
    # the sources in docs/supported_countries.md).
    def is_long_term_capital_gain(self, acquisition_timestamp: datetime, disposal_timestamp: datetime) -> bool:
        acquisition_date: date = acquisition_timestamp.date()
        last_short_term_date: date = acquisition_date + relativedelta(years=1)
        if (acquisition_date + timedelta(days=1)).day == 1:
            # relativedelta(day=31) means the last day of the month: e.g. 2024-02-28 becomes 2024-02-29.
            last_short_term_date += relativedelta(day=31)
        return disposal_timestamp.date() > last_short_term_date

    # Default accounting method to use if the user doesn't specify one on the command line
    def get_default_accounting_method(self) -> str:
        return "fifo"

    # Set of accounting methods accepted in the country. hifo and lofo sort lots by spot_price, hifo_basis and lofo_basis by cost basis per
    # unit (purchase fees included): a taxpayer's recorded rule can be either (e.g. Rev. Proc. 2024-28 describes a highest-basis order), and
    # each method keeps its meaning in every year.
    def get_accounting_methods(self) -> Set[str]:
        return {"fifo", "hifo", "lifo", "lofo", "hifo_basis", "lofo_basis"}

    # Default set of generators to use if the user doesn't specify them on the command line
    def get_report_generators(self) -> Set[str]:
        return {
            "open_positions",
            "opening_allocation",
            "rp2_full_report",
            "us.tax_report_us",
        }

    # Default language to use at report generation if the user doesn't specify it on the command line (in ISO 639-1 format)
    def get_default_generation_language(self) -> str:
        return "en"

    # Treas. Reg. §1.1012-1(j)(6): basis identification per wallet or account "is applicable to all acquisitions and dispositions of
    # digital assets on or after January 1, 2025". Earlier years use universal application, which Rev. Proc. 2024-28 recognizes for the
    # transition. RP2 doesn't support a per-wallet history before 2025 (taxpayers who tracked wallets earlier are not covered yet), so each
    # period allows exactly one mode and the user doesn't need to choose.
    def get_application_policy(self) -> ApplicationPolicy:
        return _US_APPLICATION_POLICY

    # The fee of a transfer between the taxpayer's own wallets is a disposal: the coins used to pay for the transfer are disposed of, with a
    # gain or loss (IRS digital-asset FAQ A81 and A97), and they aren't a transaction cost that could be added to the basis of the coins
    # received (A53).
    def get_transfer_fee_treatment(self) -> TransferFeeTreatment:
        return TransferFeeTreatment.DISPOSAL

    # The US rules of per-wallet application (see USPerWalletPolicy).
    def get_per_wallet_policy(self) -> Optional[AbstractPerWalletPolicy]:
        return _US_PER_WALLET_POLICY

    # From January 1st, 2025, the digital asset transaction costs of an exchange of digital assets are allocable only to the disposition of
    # the digital assets given (Treas. Reg. §1.1012-1(h)(2)(ii)(B) and §1.1001-7(b)(2)(ii)(A), for dispositions on or after January 1, 2025:
    # §1.1001-7(c)): they reduce its amount realized, and aren't part of the basis of the digital assets received. Before 2025, RP2 keeps the
    # treatment of RP2 1.7.2. The date is the tax date of the exchange (in the tax time zone).
    def get_exchange_cost_treatment(self, tax_date: date) -> ExchangeCostTreatment:
        return ExchangeCostTreatment.DISPOSITION if tax_date >= _EXCHANGE_COST_RULES_START else ExchangeCostTreatment.ACQUISITION

    # From January 1st, 2025 (Treas. Reg. §1.1012-1(j)(6)), the units of a digital asset that a broker withholds from the units received in
    # an exchange, for backup withholding (section 3406) or to pay for its services, are deemed identified as the units disposed of
    # (§1.1012-1(j)(3)(iii); answer A91 of the IRS digital asset FAQ, see docs/supported_countries.md): units received, disposed of at their
    # value, with no gain or loss (A98, and §1.1001-7(b)(5)(v), Example 5, for a service fee). Then:
    # - the value of units withheld to pay for the services of the broker is a digital asset transaction cost, which goes exclusively to the
    #   disposition of the digital assets given (§1.1012-1(h)(2)(ii)(C); A99);
    # - units withheld for backup withholding pay a tax withheld, which isn't a transaction cost, so the disposition doesn't change.
    # Before 2025, RP2 keeps the treatment of RP2 1.7.2. The date is the tax date of the exchange (in the tax time zone).
    def get_withholding_treatment(self, tax_date: date, purpose: WithholdingPurpose) -> WithholdingTreatment:
        if tax_date < _EXCHANGE_COST_RULES_START:
            return WithholdingTreatment.CRYPTO_FEE
        return WithholdingTreatment.WITHHELD_FEE if purpose == WithholdingPurpose.SERVICE_FEE else WithholdingTreatment.WITHHELD_TAX

    # Without the timezone field of the country.us section, the date of each transaction is the date of its timestamp, in the time zone of
    # the timestamp, which can differ from the taxpayer's date: e.g. 2024-01-01T03:00:00Z is on January 1st, 2024, but on December 31st, 2023
    # in New York. RP2 warns, without assuming a time zone. A report that reaches 2025 needs the field anyway (per-wallet application).
    def get_missing_tax_timezone_warning(self) -> Optional[str]:
        return (
            "No tax time zone: the timezone field of the country.us section of the configuration file isn't set, so the date of each "
            "transaction is the date of its timestamp, in the time zone of the timestamp (e.g. 2024-01-01T03:00:00Z is on January 1st, 2024, "
            "but on December 31st, 2023 in New York). Set timezone to your time zone (e.g. America/New_York) to compute dates, tax years and "
            "holding periods in it (see docs/input_files.md)"
        )


# The effective date of the US rules of the costs of digital asset exchanges (§1.1001-7(c)) and of the units withheld to pay them.
_EXCHANGE_COST_RULES_START: date = date(2025, 1, 1)


# US-specific entry point
def rp2_entry() -> None:
    rp2_main(US())
