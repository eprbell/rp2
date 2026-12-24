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

# R08 of the second review of eprbell/rp2#155: the basis methods. hifo and lofo sort lots by spot_price, the price per unit of the input,
# which purchase fees don't change. hifo_basis and lofo_basis sort them by cost basis per unit, fiat_in_with_fee / crypto_in of the original
# lot (see get_cost_basis_per_unit()), so purchase fees and an explicit fiat_in_with_fee count. The two orders differ when fees (or explicit
# totals) change the order of the lots: e.g. A, 1 coin bought at $100 with a $50 fee ($150 per coin), and B, 1 coin bought at $120 without
# fees. HIFO sells B first, HIFO_BASIS A. The basis methods are used for sales, transfers and the opening allocation, with the tie rule of
# the other methods (see get_lot_sort_key()). Only the US plugin accepts them.

import unittest
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple, cast

from input_file_common import ROOT_PATH, InputRow, RP2Run, run_rp2
from ods_diff import ReportCell, read_sheet_cells
from per_wallet_common import _COINBASE, _KRAKEN, AbstractPerWalletTest, _allocation_config, _create_configuration, _In, _Intra, _Out

from rp2.abstract_accounting_method import AbstractAccountingMethod
from rp2.accounting_method_loader import load_accounting_method
from rp2.computed_data import ComputedData
from rp2.configuration import Configuration
from rp2.gain_loss import GainLoss
from rp2.rp2_decimal import RP2Decimal
from rp2.tax_engine import compute_tax, compute_tax_per_wallet

_METHOD_NAMES: List[str] = ["hifo", "hifo_basis", "lofo", "lofo_basis"]


# The coins (and their cost basis) that a taxable event took from an original lot.
class _Take(NamedTuple):
    lot: str
    crypto_amount: RP2Decimal
    fiat_cost_basis: RP2Decimal


# What the taxable event took, in the order it took it.
def _takes(computed_data: ComputedData, taxable_event: str) -> List[_Take]:
    result: List[_Take] = []
    for entry in computed_data.gain_loss_set:
        gain_loss = cast(GainLoss, entry)
        if gain_loss.taxable_event.unique_id == taxable_event and gain_loss.acquired_lot is not None:
            result.append(_Take(gain_loss.acquired_lot.original_lot.unique_id, gain_loss.crypto_amount, gain_loss.fiat_cost_basis))
    return result


# Through the transaction API.
class TestBasisMethods(AbstractPerWalletTest):
    def _compute(self, method_name: str, transactions: List[object], configuration: Optional[Configuration] = None) -> Tuple[ComputedData, ComputedData]:
        configuration = configuration or _create_configuration()
        method: AbstractAccountingMethod = load_accounting_method(method_name)
        universal = compute_tax(configuration, self._create_accounting_engine({1970: method}), self._create_input_data(configuration, transactions))
        per_wallet = compute_tax_per_wallet(configuration, self._create_accounting_engine({1970: method}), self._create_input_data(configuration, transactions))
        return universal, per_wallet

    # The example above, with a sale of 1 coin, before the switch (2024: universal application in both computations) and after it (2025):
    # HIFO and LOFO_BASIS sell B ($120 of cost basis), HIFO_BASIS and LOFO sell A ($150).
    def test_price_and_basis_orders_differ(self) -> None:
        want_lots: Dict[str, str] = {"hifo": "B", "hifo_basis": "A", "lofo": "A", "lofo_basis": "B"}
        want_cost_basis: Dict[str, RP2Decimal] = {"A": RP2Decimal("150"), "B": RP2Decimal("120")}
        for year in ("2024", "2025"):
            transactions: List[object] = [
                _In("A", f"{year}-01-02T00:00:00+00:00", "Coinbase", "Buy", "100", "1", fiat_fee="50"),
                _In("B", f"{year}-01-03T00:00:00+00:00", "Coinbase", "Buy", "120", "1"),
                _Out("S", f"{year}-03-01T00:00:00+00:00", "Coinbase", "200", "1"),
            ]
            for method_name in _METHOD_NAMES:
                with self.subTest(year=year, method=method_name):
                    universal, per_wallet = self._compute(method_name, transactions)
                    lot: str = want_lots[method_name]
                    want: List[_Take] = [_Take(lot, RP2Decimal("1"), want_cost_basis[lot])]
                    self.assertEqual(_takes(universal, "S"), want)
                    self.assertEqual(_takes(per_wallet, "S"), want)

    # A lot partly sold before the switch keeps its cost per coin after it. A: 2 coins at $100 with a $100 fee ($150 per coin), B: 1 coin at
    # $140, both bought in 2024. With HIFO_BASIS a sale of 1 coin in 2024 takes half of A, and a sale of 1 coin in 2025, after the opening
    # allocation, takes the other half ($150 per coin is still more than $140). With LOFO_BASIS the first sale takes B and the second half of A.
    def test_partial_lot_across_the_switch(self) -> None:
        transactions: List[object] = [
            _In("A", "2024-01-02T00:00:00+00:00", "Coinbase", "Buy", "100", "2", fiat_fee="100"),
            _In("B", "2024-01-03T00:00:00+00:00", "Coinbase", "Buy", "140", "1"),
            _Out("S1", "2024-06-01T00:00:00+00:00", "Coinbase", "200", "1"),
            _Out("S2", "2025-03-01T00:00:00+00:00", "Coinbase", "200", "1"),
        ]
        for method_name, want_first_sale in (("hifo_basis", "A"), ("lofo_basis", "B")):
            with self.subTest(method=method_name):
                configuration = _create_configuration(_allocation_config((_COINBASE,), method_name))
                universal, per_wallet = self._compute(method_name, transactions, configuration)
                for computed_data in (universal, per_wallet):
                    first: List[_Take] = [_Take(want_first_sale, RP2Decimal("1"), RP2Decimal("150" if want_first_sale == "A" else "140"))]
                    second: List[_Take] = [_Take("A", RP2Decimal("1"), RP2Decimal("150"))]
                    self.assertEqual(_takes(computed_data, "S1"), first)
                    self.assertEqual(_takes(computed_data, "S2"), second)

    # The opening allocation sorts the unused lots with its method. A ($100 with a $50 fee) and B ($120) are bought on Coinbase in 2024, and 1
    # coin moves to Kraken. At the switch each wallet holds 1 coin, and with the wallet order Kraken, Coinbase, Kraken gets the first lot in
    # the order of the method: A with HIFO_BASIS and LOFO, B with HIFO and LOFO_BASIS.
    def test_opening_allocation(self) -> None:
        transactions: List[object] = [
            _In("A", "2024-01-02T00:00:00+00:00", "Coinbase", "Buy", "100", "1", fiat_fee="50"),
            _In("B", "2024-01-03T00:00:00+00:00", "Coinbase", "Buy", "120", "1"),
            _Intra("T", "2024-06-01T00:00:00+00:00", "Coinbase", "Kraken", "130", "1", "1"),
            _In("C", "2025-02-01T00:00:00+00:00", "Coinbase", "Buy", "130", "1"),
        ]
        want_kraken_lot: Dict[str, str] = {"hifo": "B", "hifo_basis": "A", "lofo": "A", "lofo_basis": "B"}
        for method_name in _METHOD_NAMES:
            with self.subTest(allocation_method=method_name):
                configuration = _create_configuration(_allocation_config((_KRAKEN, _COINBASE), method_name))
                per_wallet = compute_tax_per_wallet(configuration, self._create_accounting_engine(None), self._create_input_data(configuration, transactions))
                allocation = per_wallet.opening_allocation
                assert allocation is not None
                kraken_lots: List[str] = [lot.original_lot.unique_id for lot in allocation.get_allocated_lots(_KRAKEN)]
                want: List[str] = [want_kraken_lot[method_name]]
                self.assertEqual(kraken_lots, want)

    # A transfer takes its coins with the method of its year. In 2025 Kraken holds A ($100 with a $50 fee) and C ($120), and sends 1 coin to
    # Coinbase, which then sells it: the coin of A with HIFO_BASIS and LOFO, the coin of C with HIFO and LOFO_BASIS.
    def test_transfer(self) -> None:
        transactions: List[object] = [
            _In("A", "2025-01-02T00:00:00+00:00", "Kraken", "Buy", "100", "1", fiat_fee="50"),
            _In("C", "2025-01-03T00:00:00+00:00", "Kraken", "Buy", "120", "1"),
            _Intra("T", "2025-02-01T00:00:00+00:00", "Kraken", "Coinbase", "130", "1", "1"),
            _Out("S", "2025-03-01T00:00:00+00:00", "Coinbase", "200", "1"),
        ]
        want_lots: Dict[str, str] = {"hifo": "C", "hifo_basis": "A", "lofo": "A", "lofo_basis": "C"}
        want_cost_basis: Dict[str, RP2Decimal] = {"A": RP2Decimal("150"), "C": RP2Decimal("120")}
        for method_name in _METHOD_NAMES:
            with self.subTest(method=method_name):
                _, per_wallet = self._compute(method_name, transactions)
                lot: str = want_lots[method_name]
                want: List[_Take] = [_Take(lot, RP2Decimal("1"), want_cost_basis[lot])]
                self.assertEqual(_takes(per_wallet, "S"), want)

    # Lots with the same cost per coin tie, and the tie rule takes the one acquired first, also after a transfer. A costs $150 per coin
    # ($100 with a $50 fee) and is bought on Coinbase on January 3rd, 2025; B costs $150 per coin and is bought on Kraken on January 2nd and
    # moved to Coinbase on February 1st. A sale of 1 coin on Coinbase takes B with both basis methods, as universal application does.
    def test_ties_on_cost_per_coin(self) -> None:
        transactions: List[object] = [
            _In("A", "2025-01-03T00:00:00+00:00", "Coinbase", "Buy", "100", "1", fiat_fee="50"),
            _In("B", "2025-01-02T00:00:00+00:00", "Kraken", "Buy", "150", "1"),
            _Intra("T", "2025-02-01T00:00:00+00:00", "Kraken", "Coinbase", "150", "1", "1"),
            _Out("S", "2025-03-01T00:00:00+00:00", "Coinbase", "200", "1"),
        ]
        for method_name in ("hifo_basis", "lofo_basis"):
            with self.subTest(method=method_name):
                universal, per_wallet = self._compute(method_name, transactions)
                want: List[_Take] = [_Take("B", RP2Decimal("1"), RP2Decimal("150"))]
                self.assertEqual(_takes(universal, "S"), want)
                self.assertEqual(_takes(per_wallet, "S"), want)


# Through input files and the commands of the countries.
class TestBasisMethodsThroughInput(unittest.TestCase):
    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name

    def _run(self, name: str, command: Tuple[str, ...]) -> RP2Run:
        output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path(name)
        # A: 1 coin at $100 with an explicit fiat_in_with_fee of $160 (so its cost basis is $160: there is no fee, and the input warns that
        # fiat_in_with_fee != fiat_in_no_fee + fiat_fee), B: 1 coin at $150, then a sale of 1 coin, all in 2023 (universal application).
        in_rows: List[InputRow] = [
            ["2023-01-02T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 1.0, 100.0, "", 160.0, "", "A", ""],
            ["2023-01-03T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 1.0, 150.0, "", "", "", "B", ""],
        ]
        out_rows: List[InputRow] = [["2023-03-01T15:00Z", "Coinbase", "Bob", "", "", "Sell", "B1", 1.0, 200.0, 0.0, "", "", "S", ""]]
        return run_rp2(output_dir, in_rows, out_rows, [], per_wallet=False, command=command)

    # rp2_us accepts the basis methods with -m. With an explicit fiat_in_with_fee, HIFO_BASIS sells A ($160 per coin) and LOFO_BASIS B ($150),
    # while HIFO, which sorts by spot_price, sells B ($150 > $100).
    def test_explicit_fiat_in_with_fee(self) -> None:
        for method_name, want_lot, want_cost_basis in (("hifo_basis", "A", "160.0"), ("lofo_basis", "B", "150.0"), ("hifo", "B", "150.0")):
            with self.subTest(method=method_name):
                run_result = self._run(f"explicit_total_{method_name}", ("rp2_us", "-m", method_name))
                self.assertEqual(run_result.returncode, 0, msg=run_result.output)
                report_path: Path = run_result.report_dir / Path(f"{run_result.prefix}{method_name}_tax_report_us.ods")
                rows: List[List[ReportCell]] = read_sheet_cells(report_path, "Capital Gains") or []
                # Acquired lot unique id and cost basis of each row of B1.
                sales: List[List[str]] = [[cells[11].text, cells[5].text] for cells in rows if len(cells) > 11 and cells[1].text == "B1"]
                want: List[List[str]] = [[want_lot, want_cost_basis]]
                self.assertEqual(sales, want)

    # Only the US plugin accepts the basis methods: rp2_es rejects them with -m before reading the input.
    def test_other_countries_reject_basis_methods(self) -> None:
        for method_name in ("hifo_basis", "lofo_basis"):
            with self.subTest(method=method_name):
                run_result = self._run(f"es_{method_name}", ("rp2_es", "-m", method_name))
                self.assertNotEqual(run_result.returncode, 0, msg=run_result.output)
                self.assertIn(f"argument -m/--method: invalid choice: '{method_name}'", run_result.output)


if __name__ == "__main__":
    unittest.main()
