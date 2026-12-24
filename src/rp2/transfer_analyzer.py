# Copyright 2024 eprbell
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
from typing import Dict, List, NamedTuple, Optional

from prezzemolo.avl_tree import AVLTree

from rp2.abstract_accounting_method import AbstractAccountingMethod, AbstractFeatureBasedAccountingMethod
from rp2.abstract_transaction import AbstractTransaction
from rp2.account import Account
from rp2.accounting_engine import get_years_and_accounting_methods
from rp2.configuration import MAX_DATE, MIN_DATE, Configuration
from rp2.gain_loss import GainLoss
from rp2.in_transaction import InTransaction
from rp2.input_data import InputData
from rp2.intra_transaction import IntraTransaction
from rp2.lot_consumption import LotPiece, pair_earning, pair_with_lots
from rp2.out_transaction import OutTransaction
from rp2.per_wallet_policy import get_per_wallet_policy, get_policy_accounting_method
from rp2.per_wallet_transactions import PerWalletTransactions
from rp2.rp2_decimal import ZERO, RP2Decimal
from rp2.rp2_error import RP2RuntimeError, RP2TypeError, RP2ValueError
from rp2.wallet_lot import WalletLot

# Transactions with the same timestamp are processed in this order (then by row): funds that arrive at a given instant (acquisitions
# and transfers) are available to disposals that occur at the same instant.
_TRANSACTION_CLASS_2_RANK: Dict[type, int] = {InTransaction: 0, IntraTransaction: 1, OutTransaction: 2}


# Sort key of a transaction: transactions are processed by time, then by class (see _TRANSACTION_CLASS_2_RANK). Example: a buy and a sale at
# 10:00 are processed buy first, so the sale can use the coins just bought. Python's sort is stable, so transactions of the same class at the
# same instant keep the order of the input data, as in universal application (see _universal_processing_order() in input_data.py): the order
# of their table, in which the fee-only out-transactions that the parser creates for the crypto fees of in-transactions come after the rows
# of the input. They have negative rows, so ordering by row would put them first. Example: a purchase with a crypto fee and a sale at the
# same instant: in both applications the sale takes its coins first, then the fee.
class _TransactionProcessingKey(NamedTuple):
    timestamp: float
    class_rank: int


def _transaction_processing_order(transaction: AbstractTransaction) -> _TransactionProcessingKey:
    return _TransactionProcessingKey(transaction.timestamp.timestamp(), _TRANSACTION_CLASS_2_RANK[type(transaction)])


class TransferAnalysisResult(NamedTuple):
    wallet_2_input_data: Dict[Account, InputData]
    # Gain/loss pairings of all taxable events, computed per wallet.
    gain_loss_list: List[GainLoss]
    # What each wallet holds at the end of the holdings date passed to analyze_and_pair() (by default, after all transactions).
    wallet_lots: List[WalletLot]


# TransferAnalyzer processes all transactions of an asset chronologically, tracking which lots are in which wallet (per-wallet application):
# - InTransactions add a lot to their wallet;
# - OutTransactions dispose of lots in their wallet;
# - IntraTransactions move lots (or parts of lots) from one wallet to another: the "to" side is modeled with artificial InTransactions
#   that point back to the original lot (from_lot) and preserve its cost basis and acquisition date. The crypto fee (sent - received) is
#   paid with the first units selected and is disposed of, with the transfer fee treatment of the country (see TransferFeeTreatment). E.g.
#   in the US, IRS FAQ A81 and A97 (digital-asset FAQs) state that the crypto used to pay for a transfer between the taxpayer's own wallets
#   is disposed of, with gain or loss, and A53 that it is not a transaction cost that could be added to the basis of the received units.
# Lots are selected with the accounting method of the year in which the transaction occurs (the same method is used for transfers and
# disposals, so transfer semantics and accounting method are always consistent within a year). While doing so, the analyzer pairs every
# taxable event with the lots it consumed and produces the resulting GainLoss objects.
# For details see https://github.com/eprbell/rp2/wiki/Adding-Per%E2%80%90Wallet-Application-to-RP2.
class TransferAnalyzer:
    def __init__(
        self,
        configuration: Configuration,
        transfer_semantics: Optional[AbstractAccountingMethod],
        universal_input_data: InputData,
        years_2_accounting_methods: Optional[AVLTree[int, AbstractAccountingMethod]] = None,
    ):
        self.__configuration = Configuration.type_check("configuration", configuration)
        # The accounting method of each year is either transfer_semantics, the same in every year, or the method of that year in
        # years_2_accounting_methods (the map of AccountingEngine): the tax engine passes the map, with None as transfer_semantics, so that
        # transfers and disposals use the same method in each year. Passing both is an error: one of them would be ignored.
        # With the map, only the years in which something is sold or moved need a method (see _get_accounting_method()): e.g. with only
        # 2026 = fifo, the purchases of 2024 and 2025 need none.
        if years_2_accounting_methods is None:
            if not isinstance(transfer_semantics, AbstractAccountingMethod):
                raise RP2TypeError(f"Parameter 'transfer_semantics' is not of type AbstractAccountingMethod: {transfer_semantics}")
            years_2_accounting_methods = AVLTree()
            years_2_accounting_methods.insert_node(MIN_DATE.year, transfer_semantics)
        elif transfer_semantics is not None:
            raise RP2TypeError(
                "Parameters 'transfer_semantics' and 'years_2_accounting_methods' can't both be given: pass one method for every year or a "
                "method for each year"
            )
        # Map each (user-facing) accounting method to the method that orders the lots of a wallet with the rules of the country (see
        # AbstractPerWalletPolicy.get_per_wallet_accounting_method()). Methods are identified by name (e.g. "fifo"): a year that uses the same
        # method as an earlier one gets the same per-wallet method.
        per_wallet_policy = get_per_wallet_policy(self.__configuration.country)
        self.__years_2_accounting_methods: AVLTree[int, AbstractFeatureBasedAccountingMethod] = AVLTree()
        self.__method_name_2_per_wallet_method: Dict[str, AbstractFeatureBasedAccountingMethod] = {}
        for year, method in get_years_and_accounting_methods(years_2_accounting_methods):
            per_wallet_method = self.__method_name_2_per_wallet_method.setdefault(
                method.name, get_policy_accounting_method(self.__configuration.country, per_wallet_policy, method)
            )
            self.__years_2_accounting_methods.insert_node(year, per_wallet_method)
        self.__universal_input_data = InputData.type_check("universal_input_data", universal_input_data)

    def _get_accounting_method(self, transaction: AbstractTransaction) -> AbstractFeatureBasedAccountingMethod:
        method = self.__years_2_accounting_methods.find_max_value_less_than(transaction.tax_year)
        if method is None:
            raise RP2RuntimeError(f"Internal error: no accounting method assigned for year {transaction.tax_year}")
        return method

    # Creates an artificial InTransaction modeling the "to" side of an IntraTransaction: a derived lot (see InTransaction.create_derived_lot())
    # with the same per-unit cost basis (including purchase fees) as from_in_transaction.
    # Its timestamp is the transfer's (when the funds become available in the destination wallet) and its cost_basis_timestamp is the
    # acquisition date of the original lot (which determines FIFO order and holding period).
    def _create_to_in_transaction(self, from_in_transaction: InTransaction, transfer_transaction: IntraTransaction, amount: RP2Decimal) -> InTransaction:
        result = InTransaction.create_derived_lot(
            source_lot=from_in_transaction,
            amount=amount,
            timestamp=transfer_transaction.timestamp,
            account=Account(transfer_transaction.to_exchange, transfer_transaction.to_holder),
            origin=transfer_transaction,
            notes=(
                f"Artificial transaction modeling the reception of {amount} {transfer_transaction.asset} "
                f"from {transfer_transaction.from_exchange}/{transfer_transaction.from_holder} "
                f"to {transfer_transaction.to_exchange}/{transfer_transaction.to_holder} on {transfer_transaction.timestamp}."
            ),
        )

        # originates_from (used to detect round trips) only contains lots that wallets actually hold during this analysis: the lot the units
        # leave from, plus the wallets that lot's units were in before (its own originates_from). It doesn't follow from_lot: past a lot
        # created by the unused basis allocation, from_lot leads to an input lot bought before the switch, which is not held by any wallet
        # here. Returning units to it would count them twice.
        # Example: 10 units bought in 2024 are allocated to wallet A at the switch as lot X. Move 4 units A -> B (lot Y), then B -> A:
        # Y.originates_from is {A: X}, so the 4 units go back to X (6 + 4 = 10 units). Following from_lot instead would also reach the 2024
        # purchase in A: its 10 units plus the 4 returned make 14 units out of 10.
        # When a wallet appears more than once, the most recent lot (the closest to this transfer) is the one that holds the units.
        from_account = Account(from_in_transaction.exchange, from_in_transaction.holder)
        result.originates_from[from_account] = from_in_transaction
        for account, lot in from_in_transaction.originates_from.items():
            result.originates_from.setdefault(account, lot)

        # to_lots records where the units went, for every lot they come from (including input lots bought before the switch).
        to_account = Account(transfer_transaction.to_exchange, transfer_transaction.to_holder)
        current_transaction: Optional[InTransaction] = from_in_transaction
        while current_transaction is not None:
            current_transaction.to_lots.setdefault(to_account, []).append(result)
            current_transaction = current_transaction.from_lot

        return result

    # True if the lot's units have already been in the transfer's destination wallet (i.e. the transfer closes a round trip).
    def _is_transaction_cycle(self, acquired_lot: InTransaction, transfer: IntraTransaction) -> bool:
        to_account = Account(transfer.to_exchange, transfer.to_holder)
        return to_account in acquired_lot.originates_from

    def _get_or_create_per_wallet_transactions(
        self, wallet_2_per_wallet_transactions: Dict[Account, PerWalletTransactions], account: Account
    ) -> PerWalletTransactions:
        if account not in wallet_2_per_wallet_transactions:
            wallet_2_per_wallet_transactions[account] = PerWalletTransactions(
                self.__configuration,
                self.__universal_input_data.asset,
                list(self.__method_name_2_per_wallet_method.values()),
                self.__universal_input_data.from_date,
                self.__universal_input_data.to_date,
            )
        return wallet_2_per_wallet_transactions[account]

    # Disposals and transfers can only come from a wallet that has received funds before.
    def _get_existing_per_wallet_transactions(
        self, wallet_2_per_wallet_transactions: Dict[Account, PerWalletTransactions], account: Account, transaction: AbstractTransaction
    ) -> PerWalletTransactions:
        if account not in wallet_2_per_wallet_transactions:
            raise RP2ValueError(f"Insufficient balance on {account}: no funds were ever received by this account before transaction: {transaction}")
        return wallet_2_per_wallet_transactions[account]

    # A disposal: its units (fee included) are taken from its own wallet and each lot piece becomes a GainLoss.
    def _process_out_transaction(
        self, wallet_2_per_wallet_transactions: Dict[Account, PerWalletTransactions], transaction: OutTransaction, gain_loss_list: List[GainLoss]
    ) -> None:
        account = Account(transaction.exchange, transaction.holder)
        per_wallet_transactions = self._get_existing_per_wallet_transactions(wallet_2_per_wallet_transactions, account, transaction)
        per_wallet_transactions.add_out_transaction(transaction)
        pieces, missing_amount = per_wallet_transactions.take(self._get_accounting_method(transaction), transaction.crypto_balance_change)
        if missing_amount > ZERO:
            raise RP2ValueError(
                f"Insufficient balance on {account} to cover out transaction "
                f"(missing {missing_amount} of {transaction.crypto_balance_change} {transaction.asset}): {transaction}"
            )
        gain_loss_list.extend(pair_with_lots(self.__configuration, transaction, pieces))

    # A transfer between wallets: the sent units are taken from the source wallet; the fee (sent - received) is paid with the first of them,
    # the rest arrive in the destination wallet. The destination wallet gets lots (and, if it's new, is created) only when units arrive: a
    # transfer that receives nothing gives it nothing. Example: send 1 coin from Coinbase to Kraken and receive 0 (the whole coin went to
    # fees): the coin is disposed of as a fee from Coinbase, and Kraken, if it never received anything before, still doesn't exist.
    def _process_intra_transaction(
        self, wallet_2_per_wallet_transactions: Dict[Account, PerWalletTransactions], transaction: IntraTransaction, gain_loss_list: List[GainLoss]
    ) -> None:
        from_account = Account(transaction.from_exchange, transaction.from_holder)
        to_account = Account(transaction.to_exchange, transaction.to_holder)
        from_per_wallet_transactions = self._get_existing_per_wallet_transactions(wallet_2_per_wallet_transactions, from_account, transaction)
        # IntraTransactions are added to from_per_wallet_transactions.
        from_per_wallet_transactions.add_intra_transaction(transaction)

        # The fee is paid with the first units the accounting method selects, like in universal application, which takes the fee of a
        # transfer as a taxable event of its own: the fee is taken first, then the received units. Example: send 3 coins and receive 2.5 with
        # FIFO from a wallet holding lot A (1 coin) and lot B (5 coins): the 0.5 coin fee comes from A, the 2.5 coins received are A's other
        # 0.5 coin and 2 coins of B.
        accounting_method = self._get_accounting_method(transaction)
        fee_pieces, missing_fee = from_per_wallet_transactions.take(accounting_method, transaction.crypto_fee)
        received_pieces, missing_received = from_per_wallet_transactions.take(accounting_method, transaction.crypto_received)
        missing_amount = missing_fee + missing_received
        if missing_amount > ZERO:
            raise RP2ValueError(
                f"Insufficient balance on {from_account} to send funds "
                f"(missing {missing_amount} of {transaction.crypto_sent} {transaction.asset}): {transaction}"
            )
        # The fee is disposed of: each fee piece is paired with its lot, as in universal application. This includes a fee worth nothing (its
        # fiat value rounds to zero with RP2Decimal's 13 decimals): a transfer with a fee is taxable (see IntraTransaction.is_taxable()), and
        # the cost basis of the fee coins is a loss. Example: a fee of 0.004 coins of a token priced at $0.00000000001 is worth
        # $0.00000000000004: if these coins cost $400, the fee is a $400 loss. A fee of fewer coins than RP2's precision (e.g.
        # 0.00000000000004 coins) is zero: it has no piece, and the transfer isn't taxable.
        gain_loss_list.extend(pair_with_lots(self.__configuration, transaction, fee_pieces))
        for piece in received_pieces:
            if transaction.is_self_transfer():
                # Self transfer (loop): the received units stay where they were.
                from_per_wallet_transactions.restore_actual_amount(
                    piece.acquired_lot, from_per_wallet_transactions.get_actual_amount(piece.acquired_lot) + piece.amount
                )
            else:
                to_per_wallet_transactions = self._get_or_create_per_wallet_transactions(wallet_2_per_wallet_transactions, to_account)
                self._deliver_received_piece(to_per_wallet_transactions, to_account, transaction, piece)

    # Adds a received lot piece to the destination wallet: normally as a new artificial InTransaction; at the end of a round trip
    # (e.g. A->B->A) by returning the units to the lot they left from.
    def _deliver_received_piece(
        self,
        to_per_wallet_transactions: PerWalletTransactions,
        to_account: Account,
        transaction: IntraTransaction,
        piece: LotPiece,
    ) -> None:
        if self._is_transaction_cycle(piece.acquired_lot, transaction):
            # Transaction cycle detected: the to_account has already been visited. Return the amount to the start-of-cycle lot (which has the
            # same per-unit basis and acquisition date, since transfers never change the basis of the units they move).
            start_of_cycle: InTransaction = piece.acquired_lot.originates_from[to_account]
            returned_amount = to_per_wallet_transactions.get_actual_amount(start_of_cycle) + piece.amount
            # The lot can't get back more coins than it was acquired with. Each transfer can send up to 0.00000000000005 coins more than the
            # wallet holds (amounts are compared with RP2Decimal's 13 decimals, see lot_consumption.take_lots()), and along a round trip the
            # excess adds up: past the precision, the amounts of the transfers don't add up, an input error. Example: buy 1 coin, then send
            # it Coinbase -> Kraken -> BlockFi -> Coinbase, each time 0.00000000000004 coins more than the wallet holds: the lot would get
            # back 1.00000000000008 coins.
            if returned_amount > start_of_cycle.crypto_in:
                raise RP2ValueError(
                    f"Transfer {transaction.get_name()} returns {piece.amount} {transaction.asset} to lot {start_of_cycle.get_name()} of "
                    f"{to_account.exchange}/{to_account.holder}, which would then hold {returned_amount} {transaction.asset}: more than the "
                    f"{start_of_cycle.crypto_in} {transaction.asset} it was acquired with. The transfers of these coins send more than their "
                    f"wallets hold, by more than RP2's precision (13 decimals): check their amounts. {transaction}"
                )
            to_per_wallet_transactions.restore_actual_amount(start_of_cycle, returned_amount)
            return
        to_per_wallet_transactions.add_acquired_lot(self._create_to_in_transaction(piece.acquired_lot, transaction, piece.amount))

    # Performs transfer analysis on the universal InputData. Returns one InputData per wallet, the per-wallet gain/loss pairings of all
    # taxable events and what each wallet holds at the end of holdings_date. Transactions are processed in a single chronological pass (see
    # _transaction_processing_order()), so every disposal or transfer sees exactly the lots its wallet holds at that moment.
    # The holdings are recorded when the pass reaches the first transaction whose tax date (see Configuration.tax_timezone) is after
    # holdings_date, like BalanceSet does, so that they match the balances at that date. Example: buy in January, sell in May, holdings_date in April:
    # the holdings include the January lot, untouched by the May sale.
    def analyze_and_pair(self, holdings_date: date = MAX_DATE) -> TransferAnalysisResult:
        # A datetime is also a date, but it can't be compared with the dates of the transactions.
        if not isinstance(holdings_date, date) or isinstance(holdings_date, datetime):
            raise RP2TypeError(f"Parameter 'holdings_date' is not of type date: {holdings_date}")
        self._clear_to_lots()
        all_transactions: List[AbstractTransaction] = []
        for transaction_set in [
            self.__universal_input_data.unfiltered_in_transaction_set,
            self.__universal_input_data.unfiltered_out_transaction_set,
            self.__universal_input_data.unfiltered_intra_transaction_set,
        ]:
            # The isinstance() check only narrows the type of the set's entries (always transactions). Each set lists its entries by time, in
            # the order of its table at the same instant: the sort below keeps that order within each class.
            all_transactions.extend(transaction for transaction in transaction_set if isinstance(transaction, AbstractTransaction))
        all_transactions.sort(key=_transaction_processing_order)

        gain_loss_list: List[GainLoss] = []
        wallet_2_per_wallet_transactions: Dict[Account, PerWalletTransactions] = {}
        wallet_lots: Optional[List[WalletLot]] = None
        for transaction in all_transactions:
            if wallet_lots is None and transaction.tax_date > holdings_date:
                wallet_lots = self._get_wallet_lots(wallet_2_per_wallet_transactions)
            if isinstance(transaction, InTransaction):
                account = Account(transaction.exchange, transaction.holder)
                self._get_or_create_per_wallet_transactions(wallet_2_per_wallet_transactions, account).add_acquired_lot(transaction)
                if transaction.is_earning():
                    gain_loss_list.append(pair_earning(self.__configuration, transaction))
            elif isinstance(transaction, OutTransaction):
                self._process_out_transaction(wallet_2_per_wallet_transactions, transaction, gain_loss_list)
            elif isinstance(transaction, IntraTransaction):
                self._process_intra_transaction(wallet_2_per_wallet_transactions, transaction, gain_loss_list)
            else:
                raise RP2ValueError(f"Internal error: invalid transaction class: {transaction}")

        if wallet_lots is None:
            # No transaction is dated after holdings_date: the holdings are the final ones.
            wallet_lots = self._get_wallet_lots(wallet_2_per_wallet_transactions)

        # Convert per-wallet transactions to input_data.
        wallet_2_input_data: Dict[Account, InputData] = {
            wallet: per_wallet_transactions.to_input_data() for wallet, per_wallet_transactions in wallet_2_per_wallet_transactions.items()
        }
        return TransferAnalysisResult(wallet_2_input_data, gain_loss_list, wallet_lots)

    # Empties to_lots of the lots the analysis starts from, so that it only describes this analysis. The analysis adds each lot it creates to
    # to_lots of the lots its units come from (see _create_to_in_transaction()): the lots of the input data and, through from_lot, the lots
    # those come from (for a lot allocated at the switch, the input lot bought before it). They are the same objects every time the asset
    # is analyzed again (e.g. when compute_tax_per_wallet() runs twice on the same input data): without this, the lots of every analysis
    # would add up. Example: buy 2 coins on Coinbase (lot i1) and send them to Kraken (transfer t1). The first analysis creates Kraken's lot
    # t1/-1, a second one t1/-2: i1.to_lots is then {Kraken: [t1/-2]}, not {Kraken: [t1/-1, t1/-2]}, which links to a lot no wallet holds.
    def _clear_to_lots(self) -> None:
        for entry in self.__universal_input_data.unfiltered_in_transaction_set:
            current_lot = entry if isinstance(entry, InTransaction) else None
            while current_lot is not None:
                current_lot.to_lots.clear()
                current_lot = current_lot.from_lot

    # What each wallet holds right now: one WalletLot for every lot with units left in the wallet (sorted by wallet, then by lot order).
    @staticmethod
    def _get_wallet_lots(wallet_2_per_wallet_transactions: Dict[Account, PerWalletTransactions]) -> List[WalletLot]:
        result: List[WalletLot] = []
        for account in sorted(wallet_2_per_wallet_transactions):
            per_wallet_transactions = wallet_2_per_wallet_transactions[account]
            for lot in per_wallet_transactions.acquired_lot_list:
                amount = per_wallet_transactions.get_actual_amount(lot)
                if amount > ZERO:
                    result.append(WalletLot(account, lot, amount))
        return result
