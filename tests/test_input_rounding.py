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

# A wallet that the spreadsheet empties is empty for RP2 too, although the input parser reads amounts with 11 decimals (see
# input_rounding.py). The example, in ETH amounts: Kraken gets 0.1234567890136 and 0.2345678901236 B1 and sends everything, 0.3580246791372,
# to Coinbase, which sells it. With 11 decimals Kraken gets 0.35802467913 in all and sends 0.35802467914. Before, RP2 stopped at the
# transfer, although the input is right: "went negative (-1E-11)", or in a 2025 US report "missing 1E-11 of 0.35802467914 B1". When the
# rounding goes the other way (_REMAINDER), Kraken kept 0.00000000001 B1. If that happened before the switch to per-wallet application, RP2
# asked for an allocation rule ("2 wallets hold B1 funds"), although only Coinbase holds B1.
# The amounts of the spreadsheet decide: a wallet that sends more than it holds in the spreadsheet is still an error (see also
# test_balance_precision.py).

import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Union

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from input_file_common import (
    GENERAL_SECTION,
    HEADER_SECTIONS,
    IN_HEADER,
    INTRA_HEADER,
    OUT_HEADER,
    ROOT_PATH,
    US_COUNTRY_SECTION,
    InputRow,
    RP2Run,
    run_rp2,
    write_rp2_input,
)
from ods_diff import read_sheet_rows
from prezzemolo.avl_tree import AVLTree

from rp2.abstract_accounting_method import AbstractAccountingMethod
from rp2.abstract_transaction import AbstractTransaction
from rp2.accounting_engine import AccountingEngine
from rp2.balance import BalanceSet
from rp2.computed_data import ComputedData
from rp2.configuration import MAX_DATE, Configuration
from rp2.in_transaction import InTransaction
from rp2.input_data import InputData
from rp2.intra_transaction import IntraTransaction
from rp2.ods_parser import open_ods, parse_ods
from rp2.out_transaction import OutTransaction
from rp2.plugin.accounting_method.fifo import AccountingMethod as AccountingMethodFIFO
from rp2.plugin.country.us import US
from rp2.rp2_decimal import ZERO, RP2Decimal
from rp2.rp2_error import RP2ValueError
from rp2.tax_engine import compute_tax, compute_tax_per_wallet

_OUTPUT_DIR: Path = ROOT_PATH / Path("output") / Path(__name__)


# Two deposits and their total, as the spreadsheet has them.
class _Amounts(NamedTuple):
    first: float
    second: float
    total: float


# Read as 0.12345678901 + 0.23456789012 = 0.35802467913, and 0.35802467914: the rounded total is more than the rounded deposits.
_TOO_MUCH: _Amounts = _Amounts(0.1234567890136, 0.2345678901236, 0.3580246791372)
# Read as 0.12345678902 + 0.23456789013 = 0.35802467915, and 0.35802467914: the rounded total is less than the rounded deposits.
_REMAINDER: _Amounts = _Amounts(0.1234567890164, 0.2345678901264, 0.3580246791428)


def _buy(timestamp: str, exchange: str, amount: float, unique_id: str, price: float = 2000.0) -> InputRow:
    return [timestamp, exchange, "Bob", "", "", "Buy", "B1", amount, price, "", "", "", unique_id, ""]


def _sell(timestamp: str, exchange: str, amount: float, unique_id: str, fee: float = 0.0, total: Optional[float] = None) -> InputRow:
    return [timestamp, exchange, "Bob", "", "", "Sell", "B1", amount, 2500.0, fee, total if total is not None else "", "", unique_id, ""]


def _move(timestamp: str, from_exchange: str, to_exchange: str, sent: float, received: float, unique_id: str) -> InputRow:
    return [timestamp, from_exchange, "Bob", to_exchange, "Bob", "", "B1", sent, 2200.0, "", received, "", unique_id, ""]


# The example through the command line.
class TestInputRoundingInReports(unittest.TestCase):
    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name

    # Two deposits on Kraken, a transfer of everything to Coinbase and the sale of everything there: in 2023 (universal application, in Spain
    # and in the US), in 2025 (per-wallet application), and with the transfer in 2024 and the sale in 2025: at the switch only Coinbase holds
    # B1, so no allocation rule is needed. No wallet holds B1 at the end, so the Open Positions report has no B1.
    def test_wallet_emptied_by_a_transfer(self) -> None:
        for name, command, year, sale_year in (
            ("es_2023", "rp2_es", 2023, 2023),
            ("us_2023", "rp2_us", 2023, 2023),
            ("us_2025", "rp2_us", 2025, 2025),
            ("us_across_the_switch", "rp2_us", 2024, 2025),
        ):
            for amounts_name, amounts in (("too_much", _TOO_MUCH), ("remainder", _REMAINDER)):
                with self.subTest(name=name, amounts=amounts_name):
                    run_result: RP2Run = run_rp2(
                        _OUTPUT_DIR / Path(f"{name}_{amounts_name}"),
                        [_buy(f"{year}-03-01T12:00Z", "Kraken", amounts.first, "b1"), _buy(f"{year}-03-02T12:00Z", "Kraken", amounts.second, "b2")],
                        [_sell(f"{sale_year}-05-01T12:00Z", "Coinbase", amounts.total, "s1")],
                        [_move(f"{year}-04-01T12:00Z", "Kraken", "Coinbase", amounts.total, amounts.total, "t1")],
                        per_wallet=command == "rp2_us",
                        command=[command, "-m", "fifo"],
                    )
                    self.assertEqual(run_result.returncode, 0, msg=run_result.output)
                    rows: List[List[str]] = read_sheet_rows(run_result.get_report_path("open_positions"), "Asset - Exchange") or []
                    no_positions: List[List[str]] = []
                    self.assertEqual([row for row in rows if row[0] == "B1"], no_positions)

    # The log names the transactions whose rounding RP2 corrected, and by how much at most.
    def test_log(self) -> None:
        run_result: RP2Run = run_rp2(
            _OUTPUT_DIR / Path("log"),
            [_buy("2023-03-01T12:00Z", "Kraken", _TOO_MUCH.first, "b1"), _buy("2023-03-02T12:00Z", "Kraken", _TOO_MUCH.second, "b2")],
            [],
            [_move("2023-04-01T12:00Z", "Kraken", "Coinbase", _TOO_MUCH.total, _TOO_MUCH.total, "t1")],
            command=["rp2_us", "-m", "fifo"],
        )
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        self.assertIn(
            "INFO: B1: RP2 reads amounts with 11 decimals, and corrected the rounding of those that would take more than their wallet holds, or leave "
            "a remainder in a wallet that they empty (by 0.00000000001 B1 at most): t1\n",
            run_result.output,
        )


# What RP2 reads from a B1 sheet: the configuration and the input data.
class _ReadInput(NamedTuple):
    configuration: Configuration
    input_data: InputData

    def get_transfer(self, unique_id: str) -> IntraTransaction:
        for transaction in self.input_data.unfiltered_intra_transaction_set:
            if isinstance(transaction, IntraTransaction) and transaction.unique_id == unique_id:
                return transaction
        raise ValueError(f"no transfer {unique_id}")

    def get_out_transaction(self, unique_id: str) -> OutTransaction:
        for transaction in self.input_data.unfiltered_out_transaction_set:
            if isinstance(transaction, OutTransaction) and transaction.unique_id == unique_id:
                return transaction
        raise ValueError(f"no out-transaction {unique_id}")

    # What each wallet holds at the end, by exchange. Raises RP2ValueError if a wallet goes below zero.
    def get_balances(self) -> Dict[str, RP2Decimal]:
        return {balance.exchange: balance.final_balance for balance in BalanceSet(self.configuration, self.input_data, MAX_DATE)}


def _read(name: str, in_rows: List[InputRow], out_rows: List[InputRow], intra_rows: List[InputRow]) -> _ReadInput:
    configuration_path, input_path = write_rp2_input(_OUTPUT_DIR / Path(name), in_rows, out_rows, intra_rows, country_section=US_COUNTRY_SECTION)
    configuration: Configuration = Configuration(str(configuration_path), US())
    return _ReadInput(configuration, parse_ods(configuration, "B1", open_ods(configuration, str(input_path))))


def _create_accounting_engine() -> AccountingEngine:
    years_2_methods: AVLTree[int, AbstractAccountingMethod] = AVLTree()
    years_2_methods.insert_node(1970, AccountingMethodFIFO())
    return AccountingEngine(years_2_methods)


# The amounts that the parser reads.
class TestReadAmounts(unittest.TestCase):
    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name

    # Two deposits of the given amounts on Kraken, on March 1st and 2nd, 2025.
    @staticmethod
    def _deposits(amounts: _Amounts) -> List[InputRow]:
        return [_buy("2025-03-01T12:00Z", "Kraken", amounts.first, "b1"), _buy("2025-03-02T12:00Z", "Kraken", amounts.second, "b2")]

    # The transfer takes what Kraken holds, and as much arrives: the deposits are read as before.
    def test_transfer_of_everything(self) -> None:
        for name, amounts, want_total in (("too_much", _TOO_MUCH, "0.35802467913"), ("remainder", _REMAINDER, "0.35802467915")):
            with self.subTest(name=name):
                read_input: _ReadInput = _read(
                    f"transfer_{name}", self._deposits(amounts), [], [_move("2025-04-01T12:00Z", "Kraken", "Coinbase", amounts.total, amounts.total, "t1")]
                )
                transfer: IntraTransaction = read_input.get_transfer("t1")
                self.assertEqual((transfer.crypto_sent, transfer.crypto_received), (RP2Decimal(want_total), RP2Decimal(want_total)))
                self.assertFalse(transfer.is_taxable())
                self.assertEqual(read_input.get_balances(), {"Kraken": ZERO, "Coinbase": RP2Decimal(want_total)})

    # The fee of a transfer that empties a wallet stays the same: the units sent and those received change alike. If nothing arrives, the
    # whole amount sent is the fee, so it changes with it.
    def test_transfer_with_a_fee(self) -> None:
        for name, received, want_received, want_fee in (("part", 0.3480246791372, "0.34802467913", "0.01"), ("everything", 0.0, "0", "0.35802467913")):
            with self.subTest(fee=name):
                read_input: _ReadInput = _read(
                    f"transfer_fee_{name}", self._deposits(_TOO_MUCH), [], [_move("2025-04-01T12:00Z", "Kraken", "Coinbase", _TOO_MUCH.total, received, "t1")]
                )
                transfer: IntraTransaction = read_input.get_transfer("t1")
                self.assertEqual(
                    (transfer.crypto_sent, transfer.crypto_received, transfer.crypto_fee),
                    (RP2Decimal("0.35802467913"), RP2Decimal(want_received), RP2Decimal(want_fee)),
                )
                self.assertEqual(read_input.get_balances(), {"Kraken": ZERO, "Coinbase": RP2Decimal(want_received)})

    # A sale of everything: its amount changes, not its fee, and neither does the relation with a stated total (crypto_out_with_fee), which
    # changes too. The value of the sale is the amount times the price.
    def test_sale_of_everything(self) -> None:
        for name, fee, total in (("without_fee", 0.0, None), ("with_fee", 0.01, None), ("with_fee_and_total", 0.01, _TOO_MUCH.total)):
            with self.subTest(name=name):
                read_input: _ReadInput = _read(
                    f"sale_{name}", self._deposits(_TOO_MUCH), [_sell("2025-04-01T12:00Z", "Kraken", _TOO_MUCH.total - fee, "s1", fee, total)], []
                )
                sale: OutTransaction = read_input.get_out_transaction("s1")
                self.assertEqual((sale.crypto_out_with_fee, sale.crypto_fee), (RP2Decimal("0.35802467913"), RP2Decimal(str(fee))))
                self.assertEqual(sale.crypto_out_no_fee, sale.crypto_out_with_fee - sale.crypto_fee)
                self.assertEqual(sale.fiat_out_no_fee, sale.crypto_out_no_fee * RP2Decimal("2500"))
                self.assertEqual(read_input.get_balances(), {"Kraken": ZERO})

    # A fee-only out-transaction that takes everything: its crypto_fee changes.
    def test_fee_of_everything(self) -> None:
        fee_row: InputRow = ["2025-04-01T12:00Z", "Kraken", "Bob", "", "", "Fee", "B1", 0.0, 2500.0, _TOO_MUCH.total, "", "", "f1", ""]
        read_input: _ReadInput = _read("fee", self._deposits(_TOO_MUCH), [fee_row], [])
        fee: OutTransaction = read_input.get_out_transaction("f1")
        self.assertEqual((fee.crypto_out_no_fee, fee.crypto_fee, fee.crypto_out_with_fee), (ZERO, RP2Decimal("0.35802467913"), RP2Decimal("0.35802467913")))
        self.assertEqual(read_input.get_balances(), {"Kraken": ZERO})

    # Large amounts, with few decimals: a floating point number of 65,536 or more isn't precise to 11 decimals. RP2 reads 70000.123456 +
    # 80000.654321 as 150000.77777699999, and 150000.777777 as 150000.77777700001 (e.g. in USDC).
    def test_large_amounts(self) -> None:
        amounts: _Amounts = _Amounts(70000.123456, 80000.654321, 150000.777777)
        read_input: _ReadInput = _read(
            "large_amounts", self._deposits(amounts), [], [_move("2025-04-01T12:00Z", "Kraken", "Coinbase", amounts.total, amounts.total, "t1")]
        )
        self.assertEqual(read_input.get_transfer("t1").crypto_sent, RP2Decimal("150000.77777699999"))
        self.assertEqual(read_input.get_balances()["Kraken"], ZERO)

    # LibreOffice saves 15 digits of each number, so even the amounts of the spreadsheet may not add up to zero. The deposits are
    # 12345.678901234567 and 23456.789012345678 and the transfer is their sum, 35802.467913580245: the saved amounts leave 0.0000000001. The
    # opposite: 12345.678901234512 and 23456.789012345612, whose saved sum is 0.0000000001 more than the saved deposits.
    def test_amounts_saved_with_15_digits(self) -> None:
        for name, amounts in (
            ("remainder", _Amounts(12345.6789012346, 23456.7890123457, 35802.4679135802)),
            ("too_much", _Amounts(12345.6789012345, 23456.7890123456, 35802.4679135802)),
        ):
            with self.subTest(name=name):
                read_input: _ReadInput = _read(
                    f"15_digits_{name}", self._deposits(amounts), [], [_move("2025-04-01T12:00Z", "Kraken", "Coinbase", amounts.total, amounts.total, "t1")]
                )
                self.assertEqual(read_input.get_balances()["Kraken"], ZERO)

    # What a wallet still holds in the spreadsheet stays there: Kraken sends everything but 0.00000000002 B1 after 8 deposits that are read
    # 0.000000000004 lower each. Their rounding adds up to 0.000000000032, so without the correction the transfer takes more than Kraken holds.
    def test_transfer_of_almost_everything(self) -> None:
        deposits: List[InputRow] = [_buy(f"2025-03-0{day}T12:00Z", "Kraken", 0.100000000004, f"b{day}") for day in range(1, 9)]
        read_input: _ReadInput = _read(
            "almost_everything", deposits, [], [_move("2025-04-01T12:00Z", "Kraken", "Coinbase", 0.800000000012, 0.800000000012, "t1")]
        )
        self.assertEqual(read_input.get_transfer("t1").crypto_sent, RP2Decimal("0.79999999998"))
        self.assertEqual(read_input.get_balances(), {"Kraken": RP2Decimal("0.00000000002"), "Coinbase": RP2Decimal("0.79999999998")})

    # A difference smaller than RP2 can read (half of the 11th decimal) counts as nothing, whatever the rounding of the single amounts: a
    # transfer of 0.000000000003 B1 less than the deposits empties Kraken, and so does one of 0.000000000003 B1 more.
    def test_difference_smaller_than_rp2_can_read(self) -> None:
        for name, amounts, amount, want_total in (
            ("less", _REMAINDER, 0.3580246791398, "0.35802467915"),
            ("more", _TOO_MUCH, 0.3580246791402, "0.35802467913"),
        ):
            with self.subTest(name=name):
                read_input: _ReadInput = _read(
                    f"small_difference_{name}", self._deposits(amounts), [], [_move("2025-04-01T12:00Z", "Kraken", "Coinbase", amount, amount, "t1")]
                )
                self.assertEqual(read_input.get_transfer("t1").crypto_sent, RP2Decimal(want_total))
                self.assertEqual(read_input.get_balances()["Kraken"], ZERO)

    # A wallet that sends more than it holds in the spreadsheet is still an error, also with more decimals than RP2 reads: 0.00000000001 B1
    # more than the deposits, which RP2 reads as 0.00000000002 more.
    def test_over_send(self) -> None:
        amount: float = 0.3580246791472
        read_input: _ReadInput = _read("over_send", self._deposits(_TOO_MUCH), [], [_move("2025-04-01T12:00Z", "Kraken", "Coinbase", amount, amount, "t1")])
        self.assertEqual(read_input.get_transfer("t1").crypto_sent, RP2Decimal("0.35802467915"))
        with self.assertRaisesRegex(RP2ValueError, r'B1 balance of account "Kraken" \(holder "Bob"\) went negative \(-2E-11\)'):
            read_input.get_balances()

    # A correction never brings an amount to zero, which isn't valid: the sale of 0.00000000001 B1 stays as it is, and is an error.
    def test_amount_as_small_as_the_correction(self) -> None:
        in_rows: List[InputRow] = [_buy(f"2025-03-0{day}T12:00Z", "Kraken", 0.100000000004, f"b{day}") for day in (1, 2)]
        out_rows: List[InputRow] = [_sell("2025-04-01T12:00Z", "Kraken", 0.2, "s1"), _sell("2025-04-02T12:00Z", "Kraken", 0.000000000008, "s2")]
        read_input: _ReadInput = _read("small_amount", in_rows, out_rows, [])
        self.assertEqual(read_input.get_out_transaction("s2").crypto_out_no_fee, RP2Decimal("0.00000000001"))
        with self.assertRaisesRegex(RP2ValueError, r"went negative \(-1E-11\)"):
            read_input.get_balances()


_WALLETS: List[str] = ["Coinbase", "Kraken"]


# A step of a random history. Its units are exact: the cells hold as many digits of them as history.cell_digits.
class _Step(NamedTuple):
    kind: str  # "buy" (with a crypto fee, if fee isn't zero), "move" (from wallet to the other wallet) or "sell"
    wallet: str
    amount: Decimal  # buy: units bought; move: units sent; sell: units sold, without the fee
    fee: Decimal  # buy and sell: crypto_fee; move: units sent that don't arrive


class _History(NamedTuple):
    steps: List[_Step]
    cell_digits: int


# Random histories in which no wallet sends or sells more than it holds, and wallets are often emptied, by a transfer (with or without a
# fee) or a sale. Example: amounts of up to 1,000 units with 18 decimals, saved with 15 digits.
@st.composite
def _histories(draw: st.DrawFn, decimals: List[int], scales: List[int]) -> _History:
    scale: int = draw(st.sampled_from(scales))
    unit: Decimal = Decimal(1).scaleb(-draw(st.sampled_from(decimals)))
    # The smallest amount and the smallest remainder of a wallet that isn't emptied: much more than what the rounding adds up to.
    smallest: Decimal = Decimal(scale) / Decimal(10**6)
    balances: Dict[str, Decimal] = {wallet: Decimal(0) for wallet in _WALLETS}
    steps: List[_Step] = []

    def draw_amount(maximum: Decimal) -> Decimal:
        return Decimal(draw(st.integers(min_value=int(smallest / unit), max_value=int(maximum / unit)))) * unit

    for _ in range(draw(st.integers(min_value=3, max_value=16))):
        funded: List[str] = [wallet for wallet in _WALLETS if balances[wallet] >= smallest * 3]
        kind: str = draw(st.sampled_from(["buy", "buy", "move", "sell"])) if funded else "buy"
        wallet: str = draw(st.sampled_from(funded if kind != "buy" else _WALLETS))
        if kind == "buy":
            amount: Decimal = draw_amount(Decimal(scale))
            fee: Decimal = draw_amount(amount - smallest) if amount >= smallest * 3 and draw(st.integers(0, 3)) == 0 else Decimal(0)
            steps.append(_Step("buy", wallet, amount, fee))
            balances[wallet] += amount - fee
            continue
        taken: Decimal = balances[wallet] if draw(st.booleans()) else draw_amount(balances[wallet] - smallest)
        fee = draw_amount(taken - smallest) if taken >= smallest * 3 and draw(st.booleans()) else Decimal(0)
        balances[wallet] -= taken
        if kind == "sell":
            steps.append(_Step("sell", wallet, taken - fee, fee))
        else:
            steps.append(_Step("move", wallet, taken, fee))
            balances[_get_other_wallet(wallet)] += taken - fee
    # Sometimes everything is sold at the end.
    if draw(st.booleans()):
        steps.extend(_Step("sell", wallet, balance, Decimal(0)) for wallet, balance in balances.items() if balance > 0)
    return _History(steps, draw(st.sampled_from([15, 17])))


def _get_other_wallet(wallet: str) -> str:
    return next(other for other in _WALLETS if other != wallet)


# The parts of an ezodf document that the parser uses: a B1 sheet with the given rows, whose cells hold the values as they are.
class _Cell(NamedTuple):
    value: Union[str, float, None]


class _Sheet:
    def __init__(self, rows: List[InputRow]) -> None:
        self.__rows: List[InputRow] = rows

    def rows(self) -> List[List[_Cell]]:
        return [[_Cell(None if value == "" else value) for value in [*row, *[""] * (15 - len(row))]] for row in self.__rows]


class _Sheets:
    def __init__(self, rows: List[InputRow]) -> None:
        self.__sheet: _Sheet = _Sheet(rows)

    def names(self) -> List[str]:
        return ["B1"]

    def __getitem__(self, name: str) -> _Sheet:
        return self.__sheet


class _Document(NamedTuple):
    sheets: _Sheets
    docname: str = "random_history.ods"


class TestRandomHistories(unittest.TestCase):
    _configuration_path: Path

    @classmethod
    def setUpClass(cls) -> None:
        in_header, out_header, intra_header = HEADER_SECTIONS.split("\n\n")
        configuration_text: str = GENERAL_SECTION + "\n\n".join([in_header + "\ncrypto_fee = 14", out_header, intra_header]) + US_COUNTRY_SECTION
        cls._configuration_path = _OUTPUT_DIR / Path("random_histories.ini")
        cls._configuration_path.parent.mkdir(parents=True, exist_ok=True)
        cls._configuration_path.write_text(configuration_text, encoding="utf-8")

    # The history as RP2 reads it: a step a day from January 2nd, 2025, with the unique ids s0, s1, ...
    def _read(self, history: _History) -> _ReadInput:
        in_rows: List[InputRow] = []
        out_rows: List[InputRow] = []
        intra_rows: List[InputRow] = []
        for index, step in enumerate(history.steps):
            timestamp: str = (datetime(2025, 1, 2, tzinfo=timezone.utc) + timedelta(days=index)).isoformat()
            amount: float = _get_cell(step.amount, history)
            if step.kind == "buy":
                in_rows.append([*_buy(timestamp, step.wallet, amount, f"s{index}"), _get_cell(step.fee, history) if step.fee else ""])
            elif step.kind == "sell":
                out_rows.append(_sell(timestamp, step.wallet, amount, f"s{index}", _get_cell(step.fee, history)))
            else:
                received: float = _get_cell(step.amount - step.fee, history)
                intra_rows.append(_move(timestamp, step.wallet, _get_other_wallet(step.wallet), amount, received, f"s{index}"))
        rows: List[InputRow] = [["IN"], IN_HEADER, *in_rows, ["TABLE END"]]
        for name, header, table_rows in (("OUT", OUT_HEADER, out_rows), ("INTRA", INTRA_HEADER, intra_rows)):
            if table_rows:
                rows.extend([[name], header, *table_rows, ["TABLE END"]])
        configuration: Configuration = Configuration(str(self._configuration_path), US())
        return _ReadInput(configuration, parse_ods(configuration, "B1", _Document(_Sheets(rows))))

    # In every history, with amounts from a millionth of a unit to a billion units and up to 18 decimals:
    # - no wallet goes below zero, and a wallet that the spreadsheet empties is empty;
    # - each amount is the one of its cell, within what the rounding of the amounts of the history adds up to;
    # - the fee of a transfer isn't corrected: it's the difference of the units sent and received, each rounded;
    # - both applications compute it, and the lots that the wallets hold at the end add up to their balances.
    @settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(history=_histories(decimals=[6, 8, 11, 12, 18], scales=[1, 1000, 10**6, 10**9]))
    def test_wallets(self, history: _History) -> None:
        read_input: _ReadInput = self._read(history)
        id_2_transactions: Dict[str, List[AbstractTransaction]] = {}
        for transaction in read_input.input_data.create_all_transaction_set(read_input.configuration):
            assert isinstance(transaction, AbstractTransaction)
            id_2_transactions.setdefault(transaction.unique_id, []).append(transaction)
        exact: Dict[str, Decimal] = {wallet: Decimal(0) for wallet in _WALLETS}
        rounded: Dict[str, RP2Decimal] = {wallet: ZERO for wallet in _WALLETS}
        # The largest error of an amount of the history: half of the 11th decimal, and half of the 15th digit.
        largest_amount: Decimal = max(step.amount for step in history.steps)
        error: Decimal = Decimal("5E-12") + Decimal(5).scaleb(largest_amount.adjusted() - 15)
        for index, step in enumerate(history.steps):
            other_wallet: str = _get_other_wallet(step.wallet)
            allowed_error: Decimal = error * 3 * (index + 1)
            for transaction in id_2_transactions[f"s{index}"]:
                if isinstance(transaction, InTransaction):
                    self._assert_close(transaction.crypto_in, step.amount, allowed_error)
                    rounded[step.wallet] += transaction.crypto_in
                    exact[step.wallet] += step.amount
                elif isinstance(transaction, OutTransaction):
                    taken: Decimal = step.fee if step.kind == "buy" else step.amount + step.fee
                    self._assert_close(transaction.crypto_out_with_fee, taken, allowed_error)
                    rounded[step.wallet] -= transaction.crypto_out_with_fee
                    exact[step.wallet] -= taken
                elif isinstance(transaction, IntraTransaction):
                    self._assert_close(transaction.crypto_sent, step.amount, allowed_error)
                    want_fee: RP2Decimal = _read_cell(step.amount, history) - _read_cell(step.amount - step.fee, history)
                    self.assertEqual(transaction.crypto_fee, want_fee)
                    rounded[step.wallet] -= transaction.crypto_sent
                    rounded[other_wallet] += transaction.crypto_received
                    exact[step.wallet] -= step.amount
                    exact[other_wallet] += step.amount - step.fee
            for wallet in _WALLETS:
                self.assertGreaterEqual(rounded[wallet], ZERO)
                if exact[wallet] == 0:
                    self.assertEqual(rounded[wallet], ZERO, msg=f"{wallet} after s{index}")
        compute_tax(read_input.configuration, _create_accounting_engine(), read_input.input_data)
        computed_data: ComputedData = compute_tax_per_wallet(read_input.configuration, _create_accounting_engine(), read_input.input_data)
        held: Dict[str, RP2Decimal] = {wallet: ZERO for wallet in _WALLETS}
        for wallet_lot in computed_data.wallet_lots or []:
            held[wallet_lot.account.exchange] += wallet_lot.amount
        self.assertEqual(held, rounded)

    def _assert_close(self, amount: RP2Decimal, exact_amount: Decimal, allowed_error: Decimal) -> None:
        self.assertTrue(abs(Decimal(amount) - exact_amount) <= allowed_error, msg=f"{amount} isn't within {allowed_error} of {exact_amount}")

    # Amounts of up to 11 decimals (and 15 digits) are read as they are, so nothing is corrected: then sending 0.00000000001 more than a
    # wallet holds is an error in every history.
    @settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(history=_histories(decimals=[6, 8, 11], scales=[1, 10]), wallet=st.sampled_from(_WALLETS))
    def test_amounts_that_need_no_rounding(self, history: _History, wallet: str) -> None:
        read_input: _ReadInput = self._read(history)
        id_2_step: Dict[str, _Step] = {f"s{index}": step for index, step in enumerate(history.steps)}
        for transaction in read_input.input_data.unfiltered_intra_transaction_set:
            assert isinstance(transaction, IntraTransaction)
            step: _Step = id_2_step[transaction.unique_id]
            self.assertEqual((transaction.crypto_sent, transaction.crypto_fee), (RP2Decimal(step.amount), RP2Decimal(step.fee)))
        for transaction in read_input.input_data.unfiltered_out_transaction_set:
            assert isinstance(transaction, OutTransaction)
            step = id_2_step[transaction.unique_id]
            self.assertEqual(
                (transaction.crypto_out_no_fee, transaction.crypto_fee), (RP2Decimal(step.amount if step.kind == "sell" else 0), RP2Decimal(step.fee))
            )
        balance: Decimal = Decimal(read_input.get_balances().get(wallet, ZERO))
        over_send: _Step = _Step("move", wallet, balance + Decimal("1E-11"), Decimal(0))
        with self.assertRaisesRegex(RP2ValueError, rf'balance of account "{wallet}" .* went negative \(-1E-11\)'):
            self._read(_History([*history.steps, over_send], history.cell_digits)).get_balances()


# The number that a cell holds for an amount, with the digits that the spreadsheet program saves: e.g. 1.23456789012346 for
# 1.234567890123456789 with 15 digits.
def _get_cell(amount: Decimal, history: _History) -> float:
    return float(f"{amount:.{history.cell_digits}g}")


# The amount that RP2 reads from a cell: 11 decimals.
def _read_cell(amount: Decimal, history: _History) -> RP2Decimal:
    return RP2Decimal(f"{_get_cell(amount, history):.11f}")


if __name__ == "__main__":
    unittest.main()
