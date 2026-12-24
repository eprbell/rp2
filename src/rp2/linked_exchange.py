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
from typing import Dict, List, Mapping, NamedTuple, Optional, Sequence, Tuple

from rp2.abstract_country import AbstractCountry, ExchangeCostTreatment, WithholdingTreatment, check_plugin_result
from rp2.abstract_transaction import AbstractTransaction
from rp2.account import Account
from rp2.entry_types import ExchangeLink, TransactionType, WithholdingPurpose
from rp2.in_transaction import InTransaction
from rp2.input_data import InputData
from rp2.logger import LOGGER
from rp2.ods_parser import get_crypto_fee_note
from rp2.out_transaction import OutTransaction
from rp2.rp2_decimal import ZERO, RP2Decimal
from rp2.rp2_error import RP2ValueError


# A crypto-to-crypto exchange whose rows are linked in the input (R07 of the second review of eprbell/rp2#155). Without links, an exchange is
# a sale of the asset given (an OUT row of type SELL in its sheet) and a purchase of the asset received (an IN row of type BUY in its sheet),
# which RP2 can't tell from an unrelated sale and purchase. The purchase links to the sale with its exchange_out_asset and
# exchange_out_unique_id fields: the asset and the unique id of the sale. Fees paid in any asset to effect the exchange (OUT rows of type FEE)
# can link to the sale the same way, and the withholding field of the purchase says that the broker withheld its crypto_fee units from the
# units received, as a service fee or as backup withholding. Example: on Coinbase, 30 ETH exchanged for 1 BTC, of which the broker withheld
# 0.001 BTC as a service fee: the ETH sheet has the sale (a SELL of 30 ETH with unique id x7), and the BTC sheet has the purchase (a BUY of 1
# BTC with crypto_fee 0.001, exchange_out_asset ETH, exchange_out_unique_id x7 and withholding service_fee).
# The country decides what a link changes in the tax computation (see AbstractCountry). The fees of an exchange include the crypto fee of its
# purchase, which the input parser models as a fee-only out-transaction linked to the sale, with the withholding of the purchase, if any.
class LinkedExchange(NamedTuple):
    sale: OutTransaction
    purchase: InTransaction
    fees: Tuple[OutTransaction, ...]


# The linked exchanges of the input: asset_2_input_data must have the sheets of all the assets, so that each side of a link is found. The links
# must be consistent, or RP2 stops with an error that names the rows:
# - a link refers to exactly one OUT row of type SELL, in the sheet of the given asset, with the given unique id;
# - the rows of an exchange (sale, purchase and fees) have the same timestamp, exchange and holder;
# - a sale is linked by one purchase at most, and fees link only to sales that a purchase links to.
def resolve_linked_exchanges(asset_2_input_data: Mapping[str, InputData]) -> List[LinkedExchange]:
    link_2_purchase: Dict[ExchangeLink, InTransaction] = {}
    link_2_fees: Dict[ExchangeLink, List[OutTransaction]] = {}
    link_2_sale: Dict[ExchangeLink, OutTransaction] = {}
    for asset in sorted(asset_2_input_data):
        input_data: InputData = asset_2_input_data[asset]
        for in_transaction in input_data.unfiltered_in_transaction_set:
            if not isinstance(in_transaction, InTransaction) or in_transaction.exchange_link is None:
                continue
            link: ExchangeLink = in_transaction.exchange_link
            link_2_sale[link] = _get_sale(asset_2_input_data, link, in_transaction)
            if link in link_2_purchase:
                raise RP2ValueError(
                    f"{_describe(link_2_purchase[link])} and {_describe(in_transaction)} are both linked to {_describe(link_2_sale[link])}: "
                    "the sale of an exchange has one purchase"
                )
            link_2_purchase[link] = in_transaction
        for out_transaction in input_data.unfiltered_out_transaction_set:
            if not isinstance(out_transaction, OutTransaction) or out_transaction.exchange_link is None:
                continue
            link = out_transaction.exchange_link
            link_2_sale[link] = _get_sale(asset_2_input_data, link, out_transaction)
            link_2_fees.setdefault(link, []).append(out_transaction)
    for link, fees in link_2_fees.items():
        if link not in link_2_purchase:
            raise RP2ValueError(
                f"{_describe(fees[0])} is linked to {_describe(link_2_sale[link])}, which no purchase is linked to: a fee can be linked only to "
                "the sale of an exchange whose purchase is linked to it too"
            )
    result: List[LinkedExchange] = [LinkedExchange(link_2_sale[link], purchase, tuple(link_2_fees.get(link, []))) for link, purchase in link_2_purchase.items()]
    result.sort(key=_get_exchange_order)
    return result


# The input data with the treatment that the country gives to the linked exchanges, for the assets of asset_2_input_data, which has the
# sheets of all the assets. For each exchange, on its tax date:
# 1. the units that the broker withheld from the units received, if any, get the treatment that the country gives them for the purpose of the
#    withholding (see AbstractCountry.get_withholding_treatment()). With WithholdingTreatment.WITHHELD_FEE or WITHHELD_TAX, the purchase
#    becomes a lot of the units kept, and the fee-only out-transaction that modeled the withheld units is removed: they have no gain or loss.
#    With WITHHELD_FEE, the fee of the lot is the value of the withheld units; with WITHHELD_TAX, the lot has no fee, and RP2 logs the tax
#    withheld. With WithholdingTreatment.CRYPTO_FEE, RP2 warns that the withholding has no effect;
# 2. the costs of the exchange get the treatment that the country gives them (see AbstractCountry.get_exchange_cost_treatment()). With
#    ExchangeCostTreatment.DISPOSITION, they reduce the amount realized of the sale and aren't part of the cost basis of the purchase. The
#    costs are:
#    - the fees in the cost basis of the purchase: its cash fee (fiat_fee), the value of its crypto fee, or the value of the withheld units;
#    - the cash fee of the sale: a fiat_fee without crypto_fee (a crypto fee of the sale is already deducted: its units are part of the
#      disposal, whose amount realized is fiat_out_no_fee);
#    - the value of the FEE rows linked to the sale, in any asset.
#    The purchase is replaced by a copy without fees, the sale by a copy with the costs (see OutTransaction.fiat_exchange_costs), and each fee
#    by a copy, each with a note. Units paid as a fee are still a disposal, with their gain or loss. With ExchangeCostTreatment.ACQUISITION,
#    the costs stay as they are without the link.
# Example: 30 ETH worth $300 exchanged for 1 BTC worth $300, of which the broker withheld 0.1 BTC as a service fee, with a FEE row of 2 USDC,
# in the US in 2025: the lot of the BTC kept has 0.9 BTC with a cost basis of $270, the costs are $32, the sale of the ETH has an amount
# realized of $268, the USDC paid as a fee are a disposal, and the withheld BTC have no gain or loss.
def apply_linked_exchanges(
    country: AbstractCountry, asset_2_input_data: Mapping[str, InputData], linked_exchanges: Sequence[LinkedExchange]
) -> Dict[str, InputData]:
    currency: str = country.currency_iso_code.upper()
    replacements: _Replacements = {}
    for exchange in linked_exchanges:
        current: LinkedExchange = _apply_withholding(country, exchange, currency, replacements)
        cost_treatment = check_plugin_result(
            country.get_exchange_cost_treatment(exchange.sale.tax_date),
            ExchangeCostTreatment,
            country,
            "get_exchange_cost_treatment",
            "an ExchangeCostTreatment",
        )
        if cost_treatment == ExchangeCostTreatment.DISPOSITION:
            _apply_costs(exchange, current, currency, replacements)
    return {asset: input_data.replace_transactions(replacements.get(asset, {})) for asset, input_data in asset_2_input_data.items()}


# The transactions to replace, by asset, with None for those to remove. Transactions compare equal by row: rows of different sheets can have
# the same number, but not rows of the same sheet (the parser numbers the artificial ones from -1 down).
_Replacements = Dict[str, Dict[AbstractTransaction, Optional[AbstractTransaction]]]


def _replace(replacements: _Replacements, transaction: AbstractTransaction, replacement: Optional[AbstractTransaction]) -> None:
    replacements.setdefault(transaction.asset, {})[transaction] = replacement


# The exchange after the treatment of its withheld units (step 1 of apply_linked_exchanges()), with the purchase and the fees that the costs
# step uses, which adds the replacements of its rows.
def _apply_withholding(country: AbstractCountry, exchange: LinkedExchange, currency: str, replacements: _Replacements) -> LinkedExchange:
    purchase: InTransaction = exchange.purchase
    withheld_units: Optional[OutTransaction] = next((fee for fee in exchange.fees if fee.withholding is not None and _is_crypto_fee_of(fee, purchase)), None)
    if withheld_units is None or withheld_units.withholding is None:
        return exchange
    purpose: WithholdingPurpose = withheld_units.withholding
    units: str = f"{withheld_units.crypto_fee.normalize():f} {purchase.asset}"
    treatment: WithholdingTreatment = check_plugin_result(
        country.get_withholding_treatment(exchange.sale.tax_date, purpose), WithholdingTreatment, country, "get_withholding_treatment", "a WithholdingTreatment"
    )
    if treatment == WithholdingTreatment.CRYPTO_FEE:
        LOGGER.warning(
            "%s has withholding %s, but RP2 has no treatment of withheld units for the country (%s) on %s: its crypto_fee (%s) is a fee paid with "
            "units held before, with its gain or loss, as without the withholding",
            _describe(purchase),
            purpose.name.lower(),
            country.country_iso_code.upper(),
            exchange.sale.tax_date,
            units,
        )
        return exchange
    withheld_value: RP2Decimal = purchase.fiat_in_no_fee * withheld_units.crypto_fee / purchase.crypto_in
    # E.g. "0.1 B2 (30 USD) of the 1 B2 received (service_fee)".
    withheld: str = (
        f"{units} ({_format(withheld_value, currency)}) of the {purchase.crypto_in.normalize():f} {purchase.asset} received ({purpose.name.lower()})"
    )
    lot: InTransaction
    if treatment == WithholdingTreatment.WITHHELD_FEE:
        lot = _get_lot_of_units_kept(
            purchase,
            withheld_units.crypto_fee,
            withheld_value,
            withheld_value,
            f"The broker withheld {withheld}: they're units received, which pay a fee of the exchange with {_describe(exchange.sale)}, with no "
            "gain or loss. This lot has the units kept, and its fee is the value of the withheld units",
        )
    else:
        lot = _get_lot_of_units_kept(
            purchase,
            withheld_units.crypto_fee,
            withheld_value,
            ZERO,
            f"The broker withheld {withheld}: they're units received, which pay a tax withheld, with no gain or loss, and their value isn't a cost "
            f"of the exchange with {_describe(exchange.sale)}. This lot has the units kept",
        )
        LOGGER.info("%s: the broker withheld %s, which is tax withheld, not a cost of the exchange", _describe(purchase), withheld)
    _replace(replacements, purchase, lot)
    _replace(replacements, withheld_units, None)
    return exchange._replace(purchase=lot, fees=tuple(fee for fee in exchange.fees if fee is not withheld_units))


# The costs of exchange moved to its sale (step 2 of apply_linked_exchanges()), with its purchase and fees after step 1 (current).
def _apply_costs(exchange: LinkedExchange, current: LinkedExchange, currency: str, replacements: _Replacements) -> None:
    sale: OutTransaction = exchange.sale
    purchase: InTransaction = current.purchase
    # The fee-only out-transaction that models the crypto fee of the purchase is among the fees of the exchange: its value is in the fees of
    # the purchase, so it's left out of the linked fees, to count it once.
    purchase_fees: RP2Decimal = max(purchase.fiat_in_with_fee - purchase.fiat_in_no_fee, ZERO)
    sale_cash_fee: RP2Decimal = sale.fiat_fee if sale.crypto_fee == ZERO else ZERO
    linked_fees: List[OutTransaction] = [fee for fee in current.fees if not _is_crypto_fee_of(fee, purchase)]
    costs: RP2Decimal = purchase_fees + sale_cash_fee
    parts: List[str] = []
    if purchase_fees > ZERO:
        parts.append(f"{_format(purchase_fees, currency)} of fees of the purchase")
    if sale_cash_fee > ZERO:
        parts.append(f"{_format(sale_cash_fee, currency)} of cash fee of this sale")
    for fee in linked_fees:
        costs += fee.fiat_fee
        parts.append(f"{_format(fee.fiat_fee, currency)} of {fee.crypto_fee.normalize():f} {fee.asset} paid as a fee in {_describe(fee)}")
    if costs == ZERO:
        return
    if costs > sale.fiat_out_no_fee:
        raise RP2ValueError(
            f"The costs of the exchange of {_describe(sale)} with {_describe(purchase)} ({', '.join(parts)}) are more than the value of the sale "
            f"({_format(sale.fiat_out_no_fee, currency)}): RP2 doesn't support an amount realized below zero. Check the fees of the exchange"
        )
    _replace(
        replacements,
        sale,
        _copy_out_transaction(
            sale,
            f"The costs of its exchange with {_describe(purchase)} reduce its amount realized by {_format(costs, currency)}: {', '.join(parts)}",
            costs,
        ),
    )
    if purchase_fees > ZERO:
        note: str = (
            f"Its fees ({_format(purchase_fees, currency)}) are costs of its exchange with {_describe(sale)}: they reduce the amount realized of "
            "that sale and aren't part of the cost basis of this purchase"
        )
        _replace(replacements, exchange.purchase, _get_purchase_without_fees(purchase, note))
    for fee in current.fees:
        note = (
            f"Its value ({_format(fee.fiat_fee, currency)}) is a cost of the exchange of {_describe(sale)} with {_describe(purchase)}: it reduces "
            "the amount realized of that sale. Its units are a disposal, with their gain or loss"
        )
        _replace(replacements, fee, _copy_out_transaction(fee, note))


# True if fee is the fee-only out-transaction that models the crypto fee of purchase (see ods_parser.py): an artificial row (negative), in
# the asset of the purchase, with its unique id.
def _is_crypto_fee_of(fee: OutTransaction, purchase: InTransaction) -> bool:
    return fee.row < 0 and fee.asset == purchase.asset and fee.unique_id == purchase.unique_id


# An amount of fiat in the notes, e.g. "2.03 USD".
def _format(amount: RP2Decimal, currency: str) -> str:
    return f"{amount.normalize():f} {currency}"


# The lot of the units kept of purchase, whose broker withheld withheld_units of the units received, worth withheld_value, with the given fee
# and note: the units kept have the rest of the value of the units received (fiat_in_no_fee). The note of the parser about the fee-only
# out-transaction is removed, with it. Example: 1 B2 received worth $300, of which 0.1 B2 withheld, worth $30: a lot of 0.9 B2 worth $270,
# with a fee of $30 if the withheld units pay a fee of the exchange, or without fee if they pay a tax.
def _get_lot_of_units_kept(purchase: InTransaction, withheld_units: RP2Decimal, withheld_value: RP2Decimal, fee: RP2Decimal, note: str) -> InTransaction:
    return InTransaction(
        configuration=purchase.configuration,
        timestamp=f"{purchase.timestamp}",
        asset=purchase.asset,
        exchange=purchase.exchange,
        holder=purchase.holder,
        transaction_type=purchase.transaction_type.name,
        spot_price=purchase.spot_price,
        crypto_in=purchase.crypto_in - withheld_units,
        fiat_in_no_fee=purchase.fiat_in_no_fee - withheld_value,
        fiat_fee=fee,
        row=purchase.row,
        unique_id=purchase.unique_id,
        notes=_add_note(_remove_note(purchase.notes, get_crypto_fee_note(withheld_units, purchase.asset)), note),
        exchange_out_asset=purchase.exchange_link.asset if purchase.exchange_link else None,
        exchange_out_unique_id=purchase.exchange_link.unique_id if purchase.exchange_link else None,
    )


# A copy of purchase whose cost basis is the value of the units received, without fees, with the given note.
def _get_purchase_without_fees(purchase: InTransaction, note: str) -> InTransaction:
    return InTransaction(
        configuration=purchase.configuration,
        timestamp=f"{purchase.timestamp}",
        asset=purchase.asset,
        exchange=purchase.exchange,
        holder=purchase.holder,
        transaction_type=purchase.transaction_type.name,
        spot_price=purchase.spot_price,
        crypto_in=purchase.crypto_in,
        fiat_in_no_fee=purchase.fiat_in_no_fee,
        fiat_in_with_fee=purchase.fiat_in_no_fee,
        row=purchase.row,
        unique_id=purchase.unique_id,
        notes=_add_note(purchase.notes, note),
        exchange_out_asset=purchase.exchange_link.asset if purchase.exchange_link else None,
        exchange_out_unique_id=purchase.exchange_link.unique_id if purchase.exchange_link else None,
    )


# A copy of an out-transaction (a sale or a fee of an exchange), with the given note and, for a sale, the costs of its exchange. A fee has no
# units out besides the fee, so its value out is left to the constructor (zero).
def _copy_out_transaction(out_transaction: OutTransaction, note: str, fiat_exchange_costs: Optional[RP2Decimal] = None) -> OutTransaction:
    is_fee: bool = out_transaction.transaction_type == TransactionType.FEE
    return OutTransaction(
        configuration=out_transaction.configuration,
        timestamp=f"{out_transaction.timestamp}",
        asset=out_transaction.asset,
        exchange=out_transaction.exchange,
        holder=out_transaction.holder,
        transaction_type=out_transaction.transaction_type.name,
        spot_price=out_transaction.spot_price,
        crypto_out_no_fee=out_transaction.crypto_out_no_fee,
        crypto_fee=out_transaction.crypto_fee,
        crypto_out_with_fee=out_transaction.crypto_out_with_fee,
        fiat_out_no_fee=None if is_fee else out_transaction.fiat_out_no_fee,
        fiat_fee=out_transaction.fiat_fee,
        row=out_transaction.row,
        unique_id=out_transaction.unique_id,
        notes=_add_note(out_transaction.notes, note),
        exchange_out_asset=out_transaction.exchange_link.asset if out_transaction.exchange_link else None,
        exchange_out_unique_id=out_transaction.exchange_link.unique_id if out_transaction.exchange_link else None,
        withholding=out_transaction.withholding.name if out_transaction.withholding else None,
        fiat_exchange_costs=fiat_exchange_costs,
        # The copy of the crypto fee of a purchase is named after the purchase, like the original (see OutTransaction.get_name()). It's the
        # purchase that the parser read: the replacements of the purchase have the same row and unique id.
        crypto_fee_of=out_transaction.crypto_fee_of,
    )


def _add_note(notes: str, note: str) -> str:
    return f"{notes}; {note}" if notes else note


# notes without note, which is either all of notes or their last part (see _add_note()).
def _remove_note(notes: str, note: str) -> str:
    if notes == note:
        return ""
    return notes[: -len(f"; {note}")] if notes.endswith(f"; {note}") else notes


# Exchanges are listed by timestamp, then by sale (asset and unique id).
def _get_exchange_order(exchange: LinkedExchange) -> Tuple[datetime, str, str]:
    return (exchange.sale.timestamp, exchange.sale.asset, exchange.sale.unique_id)


# The sale that a row links to, which must be the only OUT row of type SELL with the unique id of the link in the sheet of its asset, with the
# same timestamp, exchange and holder as the row.
def _get_sale(asset_2_input_data: Mapping[str, InputData], link: ExchangeLink, transaction: AbstractTransaction) -> OutTransaction:
    if link.asset not in asset_2_input_data:
        raise RP2ValueError(f"{_describe(transaction)} is linked to the sale {link}, but the {link.asset} sheet wasn't read")
    rows: List[OutTransaction] = [
        out_transaction
        for out_transaction in asset_2_input_data[link.asset].unfiltered_out_transaction_set
        if isinstance(out_transaction, OutTransaction) and out_transaction.row > 0 and out_transaction.unique_id == link.unique_id
    ]
    sales: List[OutTransaction] = [row for row in rows if row.transaction_type == TransactionType.SELL]
    if not sales:
        other_rows: str = f": {', '.join(_describe(row) for row in rows)} has it, but isn't a SELL" if rows else ""
        raise RP2ValueError(
            f"{_describe(transaction)} is linked to the sale {link}, but the {link.asset} sheet has no OUT row of type SELL with unique id "
            f"{link.unique_id}{other_rows}"
        )
    if len(sales) > 1:
        raise RP2ValueError(
            f"{_describe(transaction)} is linked to the sale {link}, but more than one OUT row of type SELL of the {link.asset} sheet has unique id "
            f"{link.unique_id} ({', '.join(_describe(sale) for sale in sales)}): the link is ambiguous"
        )
    sale: OutTransaction = sales[0]
    account: Account = _get_account(transaction)
    if transaction.timestamp != sale.timestamp or account != _get_account(sale):
        raise RP2ValueError(
            f"{_describe(transaction)} ({transaction.timestamp}, {account.exchange}/{account.holder}) is linked to {_describe(sale)} "
            f"({sale.timestamp}, {sale.exchange}/{sale.holder}): the rows of an exchange must have the same timestamp, exchange and holder"
        )
    return sale


# The wallet of a row of an exchange: its exchange and holder.
def _get_account(transaction: AbstractTransaction) -> Account:
    if isinstance(transaction, (InTransaction, OutTransaction)):
        return Account(transaction.exchange, transaction.holder)
    raise RP2ValueError(f"Internal error: {transaction} can't be part of an exchange")


# A row in the errors, e.g. "row 7 of the BTC sheet (unique id x7)". The fee-only out-transaction that models the crypto fee of a purchase
# has no row of its own: it's named after the purchase.
def _describe(transaction: AbstractTransaction) -> str:
    unique_id: str = f" (unique id {transaction.unique_id})" if transaction.unique_id else ""
    if transaction.row > 0:
        return f"row {transaction.row} of the {transaction.asset} sheet{unique_id}"
    return f"the crypto fee of the {transaction.asset} purchase{unique_id}"
