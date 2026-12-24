# Copyright 2025 eprbell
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

# Property-based tests of per-wallet application: random, valid transaction histories across several wallets are generated and the
# following invariants are checked:
# - the lots of each wallet always add up to the wallet balance (checked after every transaction);
# - cost basis is conserved: basis acquired = basis disposed of + basis still held (with either transfer fee treatment);
# - no lot fraction is consumed twice: for every input lot, amount disposed of + amount still held (+ transfer fees, if carried over) equals
#   the lot amount;
# - the same three invariants for histories that start before the switch to per-wallet application and continue after it (unused basis
#   allocation at the switch, then transfers that often go back and forth between wallets);
# - with a single wallet, per-wallet and universal application produce the same gain/losses;
# - universal (e.g. JP) results are not affected by running the per-wallet code on the same input.
# R11 of the second review of eprbell/rp2#155 made the histories include what can make results differ: purchases with fees and stated totals
# (fiat_in_with_fee different from their value plus fee, R19 of that review), purchases at the same instant or price as an earlier one (ties
# in the order of the methods, R13), and transfers whose fee is worth less than RP2's precision while its units cost more (R20). TST-2 of
# the third review added prices below $1 to purchases, sales and transfers (see _draw_price()). Only purchases share an instant: universal
# and per-wallet application take a sale and a transfer at the same instant in different orders, by design (see AccountingEngine and
# TransferAnalyzer), so the single-wallet results could differ for them.

import unittest
from datetime import datetime, timedelta, timezone
from typing import Dict, List, NamedTuple, Optional, Set

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from per_wallet_common import _create_configuration
from prezzemolo.avl_tree import AVLTree

from rp2.abstract_accounting_method import AbstractAccountingMethod
from rp2.account import Account
from rp2.accounting_engine import AccountingEngine
from rp2.configuration import MAX_DATE, Configuration
from rp2.gain_loss import GainLoss
from rp2.in_transaction import InTransaction
from rp2.input_data import InputData
from rp2.intra_transaction import IntraTransaction
from rp2.out_transaction import OutTransaction
from rp2.per_wallet_configuration import PerWalletConfiguration
from rp2.plugin.accounting_method.fifo import AccountingMethod as AccountingMethodFIFO
from rp2.plugin.accounting_method.hifo import AccountingMethod as AccountingMethodHIFO
from rp2.plugin.accounting_method.lifo import AccountingMethod as AccountingMethodLIFO
from rp2.plugin.accounting_method.lofo import AccountingMethod as AccountingMethodLOFO
from rp2.plugin.country.jp import JP
from rp2.plugin.country.us import US
from rp2.rp2_decimal import ZERO, RP2Decimal
from rp2.rp2_error import RP2ValueError
from rp2.tax_engine import compute_tax, compute_tax_per_wallet
from rp2.transaction_set import TransactionSet
from rp2.transfer_analyzer import TransferAnalyzer

_ASSET = "B1"
_CONFIGURATION_PATH = "./config/test_data.ini"
_START = datetime(2025, 1, 1, tzinfo=timezone.utc)
_ACCOUNTS = [Account("Coinbase", "Bob"), Account("Kraken", "Bob"), Account("BlockFi", "Bob")]
_METHODS: Dict[str, AbstractAccountingMethod] = {
    "fifo": AccountingMethodFIFO(),
    "lifo": AccountingMethodLIFO(),
    "hifo": AccountingMethodHIFO(),
    "lofo": AccountingMethodLOFO(),
}
# Amounts are multiples of 0.001, to exercise lot splitting with non-integer amounts.
_QUANTUM = RP2Decimal("0.001")
# The price of a transfer whose fee is worth less than RP2's precision (13 decimals): at most 0.049 units at this price are worth at most
# $0.000000000000049, which is zero for RP2Decimal, while the price itself isn't.
_CRASHED_PRICE = RP2Decimal("0.000000000001")
_WORTHLESS_FEE = RP2Decimal("0.049")
_TOLERANCE = RP2Decimal("1e-12")


class _Step(NamedTuple):
    kind: str
    account: Account
    to_account: Account
    amount: RP2Decimal
    fee: RP2Decimal
    price: RP2Decimal
    transaction_type: str
    # in: the purchase fee in fiat, and the stated total (fiat_in_with_fee) or None for the value plus fee.
    fiat_fee: RP2Decimal = ZERO
    stated_total: Optional[RP2Decimal] = None
    # True if the step happens at the same instant as the previous one: only a purchase after a purchase (see _get_timestamps()).
    same_instant: bool = False


def _amount(draw: st.DrawFn, maximum: RP2Decimal) -> RP2Decimal:
    return RP2Decimal(draw(st.integers(min_value=1, max_value=int(maximum / _QUANTUM)))) * _QUANTUM


# A price: from $1 to $500, or 1 time in 4 below $1, from $0.0001 to $0.9999 (e.g. a token worth a fraction of a dollar). Before (TST-2 of
# the third review of eprbell/rp2#155), prices were $1 to $500, except for the worthless transfer fees (_CRASHED_PRICE).
def _draw_price(draw: st.DrawFn) -> RP2Decimal:
    if draw(st.integers(0, 3)) == 0:
        return RP2Decimal(draw(st.integers(min_value=1, max_value=9999))) / RP2Decimal("10000")
    return RP2Decimal(draw(st.integers(min_value=1, max_value=500)))


# A purchase or an income in one of accounts: sometimes at the price of an earlier purchase (purchase_prices) and at the same instant as the
# previous step, if it's a purchase too (ties in the order of the methods), and for a BUY sometimes with a fee and a stated total 1% to 5%
# above or below its value plus fee. Example: 2 units at $100 with a $1 fee, stated as $195.
def _draw_in_step(draw: st.DrawFn, accounts: List[Account], steps: List[_Step], purchase_prices: List[RP2Decimal]) -> _Step:
    price = draw(st.sampled_from(purchase_prices)) if purchase_prices and draw(st.integers(0, 3)) == 0 else _draw_price(draw)
    purchase_prices.append(price)
    account = draw(st.sampled_from(accounts))
    amount = _amount(draw, RP2Decimal("10"))
    transaction_type = draw(st.sampled_from(["Buy", "Buy", "Income", "Staking"]))
    fiat_fee = RP2Decimal(draw(st.integers(min_value=1, max_value=50))) / RP2Decimal("10") if transaction_type == "Buy" and draw(st.booleans()) else ZERO
    stated_total: Optional[RP2Decimal] = None
    if transaction_type == "Buy" and draw(st.integers(0, 3)) == 0:
        stated_total = (price * amount + fiat_fee) * RP2Decimal(100 + draw(st.sampled_from([-5, -3, -1, 1, 3, 5]))) / RP2Decimal("100")
    same_instant = bool(steps) and steps[-1].kind == "in" and draw(st.integers(0, 3)) == 0
    return _Step("in", account, account, amount, ZERO, price, transaction_type, fiat_fee, stated_total, same_instant)


# Random valid histories (no wallet ever goes negative). A transfer can have no fee, a fee paid with part of the units sent, a fee worth less
# than RP2's precision (at most _WORTHLESS_FEE units at _CRASHED_PRICE), or receive nothing (the whole amount sent is the fee). With
# round_trips, a transfer often sends funds back to the wallet they last came from (e.g. A -> B, then B -> A), to exercise the code that
# returns them to the lot they left from. For purchases see _draw_in_step().
@st.composite
def _histories(draw: st.DrawFn, accounts: List[Account], round_trips: bool = False, min_steps: int = 1) -> List[_Step]:
    balances: Dict[Account, RP2Decimal] = {account: ZERO for account in accounts}
    # The wallet that last sent funds to each wallet.
    last_sender: Dict[Account, Account] = {}
    purchase_prices: List[RP2Decimal] = []
    steps: List[_Step] = []
    for _ in range(draw(st.integers(min_value=min_steps, max_value=18))):
        funded = [account for account in accounts if balances[account] >= _QUANTUM * RP2Decimal("2")]
        kind = draw(st.sampled_from(["in", "out", "intra"])) if funded else "in"
        price = _draw_price(draw)
        if kind == "in":
            in_step: _Step = _draw_in_step(draw, accounts, steps, purchase_prices)
            steps.append(in_step)
            balances[in_step.account] += in_step.amount
        elif kind == "out":
            account = draw(st.sampled_from(funded))
            total = _amount(draw, balances[account])
            fee = _amount(draw, total) - _QUANTUM if total > _QUANTUM and draw(st.booleans()) else ZERO
            if fee >= total:
                fee = ZERO
            steps.append(_Step("out", account, account, total - fee, fee, price, "Sell"))
            balances[account] -= total
        else:
            account = draw(st.sampled_from(funded))
            to_account = draw(st.sampled_from(accounts))
            if round_trips and account in last_sender and draw(st.booleans()):
                to_account = last_sender[account]
            last_sender[to_account] = account
            sent = _amount(draw, balances[account])
            fee = ZERO
            fee_kind = draw(st.sampled_from(["none", "part", "part", "all", "worthless"]))
            if fee_kind == "part" and sent > _QUANTUM:
                fee = _amount(draw, sent - _QUANTUM)
            elif fee_kind == "all":
                # Nothing is received: the whole amount sent is the fee (R09).
                fee = sent
            elif fee_kind == "worthless" and sent > _QUANTUM:
                fee = _amount(draw, min(_WORTHLESS_FEE, sent - _QUANTUM))
                price = _CRASHED_PRICE
            steps.append(_Step("intra", account, to_account, sent, fee, price, "Move"))
            balances[account] -= sent
            balances[to_account] += sent - fee
    return steps


# A history that crosses the switch to per-wallet application, how many of its steps happen before the switch (at least one step happens
# after it) and the step whose date is the date of the report (None: no date filter). The report date is never earlier than the last step
# before the switch (December 31st), so that most examples check the per-wallet holdings, and a few check that a report ending before the
# switch has none.
class _HistoryCrossingTheSwitch(NamedTuple):
    steps: List[_Step]
    steps_before_switch: int
    report_step: Optional[int]


@st.composite
def _histories_crossing_the_switch(draw: st.DrawFn) -> _HistoryCrossingTheSwitch:
    steps = draw(_histories(_ACCOUNTS, round_trips=True, min_steps=2))
    steps_before_switch = draw(st.integers(min_value=1, max_value=len(steps) - 1))
    report_step = draw(st.one_of(st.none(), st.integers(min_value=steps_before_switch - 1, max_value=len(steps) - 1)))
    return _HistoryCrossingTheSwitch(steps, steps_before_switch, report_step)


# Steps are one day apart (at noon UTC), starting the day after _START. If steps_before_switch is given, that many steps happen in 2024
# instead (one day apart, ending on December 31st), so that the history crosses the switch to per-wallet application (January 1st, 2025).
def _get_step_timestamp(index: int, steps_before_switch: int) -> datetime:
    days = index - steps_before_switch if index < steps_before_switch else index - steps_before_switch + 1
    return _START + timedelta(days=days, hours=12)


# The instant of each step (see _get_step_timestamp()): a step at the same instant as the previous one gets its instant, unless it's the
# first step after the switch (the switch is between the two).
def _get_timestamps(steps: List[_Step], steps_before_switch: int = 0) -> List[datetime]:
    result: List[datetime] = []
    for index, step in enumerate(steps):
        same_instant: bool = step.same_instant and index > 0 and index != steps_before_switch
        result.append(result[-1] if same_instant else _get_step_timestamp(index, steps_before_switch))
    return result


def _create_input_data(configuration: Configuration, steps: List[_Step], steps_before_switch: int = 0) -> InputData:
    sets = {name: TransactionSet(configuration, name, _ASSET) for name in ("IN", "OUT", "INTRA")}
    timestamps: List[datetime] = _get_timestamps(steps, steps_before_switch)
    for row, step in enumerate(steps, start=1):
        timestamp = timestamps[row - 1].isoformat()
        if step.kind == "in":
            sets["IN"].add_entry(
                InTransaction(
                    configuration,
                    timestamp,
                    _ASSET,
                    step.account.exchange,
                    step.account.holder,
                    step.transaction_type,
                    step.price,
                    step.amount,
                    fiat_fee=step.fiat_fee if step.fiat_fee > ZERO else None,
                    fiat_in_with_fee=step.stated_total,
                    row=row,
                )
            )
        elif step.kind == "out":
            sets["OUT"].add_entry(
                OutTransaction(configuration, timestamp, _ASSET, step.account.exchange, step.account.holder, "Sell", step.price, step.amount, step.fee, row=row)
            )
        else:
            sets["INTRA"].add_entry(
                IntraTransaction(
                    configuration,
                    timestamp,
                    _ASSET,
                    step.account.exchange,
                    step.account.holder,
                    step.to_account.exchange,
                    step.to_account.holder,
                    step.price,
                    step.amount,
                    step.amount - step.fee,
                    row=row,
                )
            )
    # Like the input parser, the input data is filtered with the dates of the configuration.
    return InputData(_ASSET, sets["IN"], sets["OUT"], sets["INTRA"], from_date=configuration.from_date, to_date=configuration.to_date)


def _accounting_engine(method: AbstractAccountingMethod) -> AccountingEngine:
    tree: AVLTree[int, AbstractAccountingMethod] = AVLTree()
    tree.insert_node(1970, method)
    return AccountingEngine(tree)


def _balances(steps: List[_Step]) -> Dict[Account, RP2Decimal]:
    result: Dict[Account, RP2Decimal] = {}
    for step in steps:
        if step.kind == "in":
            result[step.account] = result.get(step.account, ZERO) + step.amount
        elif step.kind == "out":
            result[step.account] = result.get(step.account, ZERO) - step.amount - step.fee
        else:
            result[step.account] = result.get(step.account, ZERO) - step.amount
            result[step.to_account] = result.get(step.to_account, ZERO) + step.amount - step.fee
    return result


def _get_actual_amount(input_data: InputData, lot: object) -> RP2Decimal:
    assert isinstance(lot, InTransaction)
    return input_data.in_transaction_2_actual_amount.get(lot, lot.crypto_in)


# A pairing: the taxable event and the original (input) lot it was paired with ("" for income, which has no lot).
class _Pairing(NamedTuple):
    taxable_event_id: str
    original_lot_id: str


def _get_pairing(gain_loss: GainLoss) -> _Pairing:
    return _Pairing(gain_loss.taxable_event.internal_id, gain_loss.acquired_lot.original_lot.internal_id if gain_loss.acquired_lot else "")


# The coins and the cost basis of a pairing.
class _PairedAmounts(NamedTuple):
    crypto_amount: RP2Decimal
    fiat_cost_basis: RP2Decimal


# A gain/loss of universal application, reduced to values that can be compared.
class _UniversalGainLoss(NamedTuple):
    pairing: _Pairing
    amounts: _PairedAmounts


def _universal_gain_losses(configuration: Configuration, input_data: InputData) -> List[_UniversalGainLoss]:
    computed_data = compute_tax(configuration, _accounting_engine(AccountingMethodFIFO()), input_data)
    return sorted(
        _UniversalGainLoss(_get_pairing(gain_loss), _PairedAmounts(gain_loss.crypto_amount, gain_loss.fiat_cost_basis))
        for gain_loss in computed_data.gain_loss_set
        if isinstance(gain_loss, GainLoss)
    )


def _merge_gain_losses(gain_losses: List[GainLoss]) -> Dict[_Pairing, _PairedAmounts]:
    # Per-wallet may split a pairing in several pieces (one per artificial lot): merge them by pairing (taxable event, original lot).
    result: Dict[_Pairing, _PairedAmounts] = {}
    for gain_loss in gain_losses:
        pairing = _get_pairing(gain_loss)
        merged = result.get(pairing, _PairedAmounts(ZERO, ZERO))
        result[pairing] = _PairedAmounts(merged.crypto_amount + gain_loss.crypto_amount, merged.fiat_cost_basis + gain_loss.fiat_cost_basis)
    return result


_SETTINGS = settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])


class TestPerWalletProperties(unittest.TestCase):
    @_SETTINGS
    @given(steps=_histories(_ACCOUNTS), method_name=st.sampled_from(sorted(_METHODS)))
    def test_wallet_lots_add_up_to_wallet_balance_after_every_transaction(self, steps: List[_Step], method_name: str) -> None:
        configuration = Configuration(_CONFIGURATION_PATH, US())
        for length in range(1, len(steps) + 1):
            prefix = steps[:length]
            if all(step.kind != "in" for step in prefix):
                continue
            result = TransferAnalyzer(configuration, _METHODS[method_name], _create_input_data(configuration, prefix)).analyze_and_pair()
            balances = _balances(prefix)
            for account, input_data in result.wallet_2_input_data.items():
                held = RP2Decimal(sum((_get_actual_amount(input_data, lot) for lot in input_data.unfiltered_in_transaction_set), ZERO))
                self.assertEqual(held, balances.get(account, ZERO), msg=f"{account} after {length} transactions")

    @_SETTINGS
    @given(steps=_histories(_ACCOUNTS), method_name=st.sampled_from(sorted(_METHODS)))
    def test_basis_and_lot_amounts_are_conserved(self, steps: List[_Step], method_name: str) -> None:
        configuration = Configuration(_CONFIGURATION_PATH, US())
        input_data = _create_input_data(configuration, steps)
        result = TransferAnalyzer(configuration, _METHODS[method_name], input_data).analyze_and_pair()

        # Amounts and basis still held, per original lot.
        held_amount: Dict[InTransaction, RP2Decimal] = {}
        held_basis = ZERO
        for per_wallet_input_data in result.wallet_2_input_data.values():
            for entry in per_wallet_input_data.unfiltered_in_transaction_set:
                lot = entry
                assert isinstance(lot, InTransaction)
                amount = per_wallet_input_data.in_transaction_2_actual_amount.get(lot, lot.crypto_in)
                held_amount[lot.original_lot] = held_amount.get(lot.original_lot, ZERO) + amount
                held_basis += lot.fiat_in_with_fee * amount / lot.crypto_in

        disposed_amount: Dict[InTransaction, RP2Decimal] = {}
        disposed_basis = ZERO
        # A taxable event is paired with a given lot at most once (GainLoss.internal_id is "<taxable event id>-><lot id>").
        seen_gain_loss_ids: Set[str] = set()
        for gain_loss in result.gain_loss_list:
            self.assertNotIn(gain_loss.internal_id, seen_gain_loss_ids)
            seen_gain_loss_ids.add(gain_loss.internal_id)
            if gain_loss.acquired_lot is None:
                continue
            original_lot = gain_loss.acquired_lot.original_lot
            disposed_amount[original_lot] = disposed_amount.get(original_lot, ZERO) + gain_loss.crypto_amount
            disposed_basis += gain_loss.fiat_cost_basis

        acquired_basis = RP2Decimal(sum((lot.fiat_in_with_fee for lot in input_data.unfiltered_in_transaction_set), ZERO))  # type: ignore
        self.assertLess(abs(acquired_basis - disposed_basis - held_basis), _TOLERANCE * max(acquired_basis, RP2Decimal("1")))

        # Every unit of every input lot is either still held or disposed of with a gain/loss (transfer fees included: they are disposals).
        for entry in input_data.unfiltered_in_transaction_set:
            lot = entry
            assert isinstance(lot, InTransaction)
            accounted = disposed_amount.get(lot, ZERO) + held_amount.get(lot, ZERO)
            self.assertEqual(accounted, lot.crypto_in, msg=f"lot {lot.internal_id}")

    # R03 from the review of eprbell/rp2#155: the lots allocated at the switch must survive transfers back and forth between wallets. Checks
    # the invariants above on histories that start in 2024 (universal application), get their unused basis allocated to the wallets at the
    # switch, and continue in 2025 (per-wallet application), often sending funds back where they came from.
    # Example of what used to fail: buy 10 units in A in 2024, move 4 A -> B and back in 2025: "returned amount exceeds its crypto_in".
    # R04: the invariants are checked on what the wallets hold at the date of the report (ComputedData.wallet_lots, used by reports), which
    # is often in the middle of the history: the holdings must be the ones at that date, not the final ones.
    # Example: buy in January, sell in May, report up to April: the wallet still holds the January lot.
    @_SETTINGS
    @given(history=_histories_crossing_the_switch(), method_name=st.sampled_from(sorted(_METHODS)))
    def test_invariants_hold_across_the_switch(self, history: _HistoryCrossingTheSwitch, method_name: str) -> None:
        steps, steps_before_switch, report_step = history
        timestamps: List[datetime] = _get_timestamps(steps, steps_before_switch)
        to_date = MAX_DATE if report_step is None else timestamps[report_step].date()
        per_wallet_configuration = PerWalletConfiguration(
            timezone_name="UTC", unused_basis_allocation_method="fifo", unused_basis_allocation_wallet_order=tuple(_ACCOUNTS)
        )
        configuration = _create_configuration(per_wallet_configuration, to_date=to_date)
        input_data = _create_input_data(configuration, steps, steps_before_switch)
        computed_data = compute_tax_per_wallet(configuration, _accounting_engine(_METHODS[method_name]), input_data)
        wallet_lots = computed_data.wallet_lots
        if to_date < _START.date():
            # The report date is before the switch: there are no per-wallet holdings yet (reports use universal application).
            self.assertIsNone(wallet_lots)
            return
        assert wallet_lots is not None
        # The steps up to the date of the report: the ones at the same instant as the report step are included.
        reported_steps = [step for step, timestamp in zip(steps, timestamps) if timestamp.date() <= to_date]

        # Each wallet holds exactly its balance at the report date, and remember what is held per input lot. Held units keep the acquisition
        # date of their input lot.
        balances = _balances(reported_steps)
        wallet_amounts: Dict[Account, RP2Decimal] = {}
        held_amount: Dict[InTransaction, RP2Decimal] = {}
        held_basis = ZERO
        for wallet_lot in wallet_lots:
            wallet_amounts[wallet_lot.account] = wallet_amounts.get(wallet_lot.account, ZERO) + wallet_lot.amount
            held_amount[wallet_lot.original_lot] = held_amount.get(wallet_lot.original_lot, ZERO) + wallet_lot.amount
            held_basis += wallet_lot.cost_basis
            self.assertEqual(wallet_lot.acquisition_timestamp, wallet_lot.original_lot.timestamp)
        for account in _ACCOUNTS:
            self.assertEqual(wallet_amounts.get(account, ZERO), balances.get(account, ZERO), msg=f"{account}")

        # Every unit of every input lot acquired by the report date is either still held or was disposed of by then (before or after the
        # switch), and so is its basis.
        disposed_amount: Dict[InTransaction, RP2Decimal] = {}
        disposed_basis = ZERO
        for gain_loss in computed_data.gain_loss_set:
            assert isinstance(gain_loss, GainLoss)
            if gain_loss.acquired_lot is None:
                continue
            original_lot = gain_loss.acquired_lot.original_lot
            disposed_amount[original_lot] = disposed_amount.get(original_lot, ZERO) + gain_loss.crypto_amount
            disposed_basis += gain_loss.fiat_cost_basis
        acquired_lots = [lot for lot in input_data.unfiltered_in_transaction_set if isinstance(lot, InTransaction) and lot.timestamp.date() <= to_date]
        for lot in acquired_lots:
            self.assertEqual(disposed_amount.get(lot, ZERO) + held_amount.get(lot, ZERO), lot.crypto_in, msg=f"lot {lot.internal_id}")
        acquired_basis = ZERO
        for lot in acquired_lots:
            acquired_basis += lot.fiat_in_with_fee
        self.assertLess(abs(acquired_basis - disposed_basis - held_basis), _TOLERANCE * max(acquired_basis, RP2Decimal("1")))

    @_SETTINGS
    @given(steps=_histories([_ACCOUNTS[0]]), method_name=st.sampled_from(sorted(_METHODS)))
    def test_single_wallet_per_wallet_equals_universal(self, steps: List[_Step], method_name: str) -> None:
        configuration = _create_configuration()
        input_data = _create_input_data(configuration, steps)
        per_wallet = compute_tax_per_wallet(configuration, _accounting_engine(_METHODS[method_name]), input_data)
        universal = compute_tax(configuration, _accounting_engine(_METHODS[method_name]), input_data)
        per_wallet_gain_losses = [gain_loss for gain_loss in per_wallet.gain_loss_set if isinstance(gain_loss, GainLoss)]
        universal_gain_losses = [gain_loss for gain_loss in universal.gain_loss_set if isinstance(gain_loss, GainLoss)]
        self.assertEqual(_merge_gain_losses(per_wallet_gain_losses), _merge_gain_losses(universal_gain_losses))
        self.assertEqual(
            [(y.year, y.transaction_type, y.is_long_term_capital_gains, y.crypto_amount, y.fiat_gain_loss) for y in per_wallet.yearly_gain_loss_list],
            [(y.year, y.transaction_type, y.is_long_term_capital_gains, y.crypto_amount, y.fiat_gain_loss) for y in universal.yearly_gain_loss_list],
        )

    @_SETTINGS
    @given(steps=_histories(_ACCOUNTS))
    def test_universal_jp_results_are_not_affected_by_per_wallet_code(self, steps: List[_Step]) -> None:
        jp_configuration = Configuration(_CONFIGURATION_PATH, JP())
        input_data = _create_input_data(jp_configuration, steps)
        before = _universal_gain_losses(jp_configuration, input_data)
        # Per-wallet code must refuse to run for JP, which allows only universal application: the computation, and also the transfer analyzer
        # alone, because JP defines no per-wallet rules (see AbstractPerWalletPolicy). Before the country boundary of the second review, the
        # analyzer ran with the US rules, and this test checked that it didn't change JP's universal results (the analyzer changes to_lots of
        # the input lots): test_single_wallet_per_wallet_equals_universal() still checks that for US data.
        with self.assertRaisesRegex(RP2ValueError, "not supported for country 'jp'"):
            compute_tax_per_wallet(jp_configuration, _accounting_engine(AccountingMethodFIFO()), input_data)
        with self.assertRaisesRegex(RP2ValueError, "Country 'jp' doesn't define the rules of per-wallet application"):
            TransferAnalyzer(jp_configuration, AccountingMethodFIFO(), input_data)
        self.assertEqual(before, _universal_gain_losses(jp_configuration, input_data))


if __name__ == "__main__":
    unittest.main()
