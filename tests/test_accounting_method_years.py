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

# R36 of the second review of eprbell/rp2#155: the years of each annual accounting method, as the reports' legend and the log show them, must
# be the years in which the engine uses it. The engine uses, in each tax year, the method of the latest entry of the accounting_methods
# section at or before that year. Example: with 2024 = fifo and 2026 = hifo, FIFO in 2024 and 2025 and HIFO from 2026 on. Before the fix the
# legend said "1970->2024:FIFO, 2024->2026:HIFO" (each range got the method of its end year, and it started in 1970, a year with no method),
# and reversing the two entries in the configuration file gave "1970->2026:HIFO, 2024:FIFO".

import os
import re
import shutil
import unittest
from pathlib import Path
from subprocess import run
from typing import Dict, List, Optional, Tuple

from abstract_test_ods_output_diff import CONFIG_PATH, GOLDEN_PATH, INPUT_PATH, OutputPlugins
from input_file_common import US_COUNTRY_SECTION, InputRow, RP2Run, run_rp2
from linked_exchange_common import get_disposals
from ods_diff import ods_diff
from prezzemolo.avl_tree import AVLTree

from rp2.accounting_engine import AccountingMethodYears, get_accounting_method_years
from rp2.rp2_error import RP2TypeError

ROOT_PATH: Path = Path(os.path.dirname(__file__)).parent.absolute()

_PER_WALLET_DATASET: str = "test_data_per_wallet"
_PER_WALLET_PLUGINS: List[OutputPlugins] = [
    OutputPlugins.OPEN_POSITIONS,
    OutputPlugins.OPENING_ALLOCATION,
    OutputPlugins.RP2_FULL_REPORT,
    OutputPlugins.TAX_REPORT_US,
]


class TestAccountingMethodYears(unittest.TestCase):
    # Each case: the configured entries, in configuration-file order, and the description of each range.
    _CASES: List[Tuple[Dict[int, str], List[str]]] = [
        ({2024: "fifo", 2026: "hifo"}, ["2024-2025: FIFO", "2026+: HIFO"]),
        ({2026: "hifo", 2024: "fifo"}, ["2024-2025: FIFO", "2026+: HIFO"]),
        ({2020: "fifo", 2021: "lifo", 2022: "hifo", 2023: "fifo"}, ["2020: FIFO", "2021: LIFO", "2022: HIFO", "2023+: FIFO"]),
        ({2016: "hifo", 2010: "fifo", 2015: "lifo"}, ["2010-2014: FIFO", "2015: LIFO", "2016+: HIFO"]),
        ({1970: "fifo"}, ["1970+: FIFO"]),
    ]

    def test_descriptions(self) -> None:
        for entries, want in self._CASES:
            with self.subTest(entries=entries):
                got: List[str] = [method_years.get_description() for method_years in get_accounting_method_years(entries)]
                self.assertEqual(got, want)

    def test_ranges(self) -> None:
        want: List[AccountingMethodYears] = [AccountingMethodYears(2010, 2014, "fifo"), AccountingMethodYears(2015, None, "lifo")]
        self.assertEqual(get_accounting_method_years({2015: "lifo", 2010: "fifo"}), want)

    # Every year, from before the first entry to after the last one, is in the range of the method that the engine's lookup (the AVLTree that
    # AccountingEngine and TransferAnalyzer use) selects for it, and years before the first entry are in no range.
    def test_ranges_match_the_engine_lookup(self) -> None:
        for entries, _ in self._CASES:
            tree: AVLTree[int, str] = AVLTree()
            for year, method in entries.items():
                tree.insert_node(year, method)
            ranges = get_accounting_method_years(entries)
            for year in range(min(entries) - 2, max(entries) + 3):
                with self.subTest(entries=entries, year=year):
                    in_range: List[str] = [
                        method_years.accounting_method_name
                        for method_years in ranges
                        if method_years.start_year <= year and (method_years.end_year is None or year <= method_years.end_year)
                    ]
                    engine_method: Optional[str] = tree.find_max_value_less_than(year)
                    want: List[str] = [engine_method] if engine_method is not None else []
                    self.assertEqual(in_range, want)

    def test_type_check(self) -> None:
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'years_2_accounting_method_names' is not a Mapping"):
            get_accounting_method_years([2024, "fifo"])  # type: ignore


# The per-wallet golden dataset (2024 = fifo, 2026 = hifo) with the two entries in reverse order in the configuration file: the reports equal
# the golden files, legend included, and the log shows the years of each method.
class TestReversedAccountingMethods(unittest.TestCase):
    def test_reversed_entries(self) -> None:
        output_dir = ROOT_PATH / Path("output") / Path(self.__module__)
        shutil.rmtree(output_dir, ignore_errors=True)
        output_dir.mkdir(parents=True)
        config_text = (CONFIG_PATH / Path(f"{_PER_WALLET_DATASET}.ini")).read_text(encoding="utf-8")
        reversed_text = re.sub(r"^2024 = fifo\n2026 = hifo\n", "2026 = hifo\n2024 = fifo\n", config_text, flags=re.MULTILINE)
        self.assertNotEqual(reversed_text, config_text)
        config_path = output_dir / Path(f"{_PER_WALLET_DATASET}_reversed.ini")
        config_path.write_text(reversed_text, encoding="utf-8")
        result = run(
            ["rp2_us", "-o", str(output_dir), "-p", f"{_PER_WALLET_DATASET}_", str(config_path), str(INPUT_PATH / Path(f"{_PER_WALLET_DATASET}.ods"))],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        self.assertIn("Accounting methods: 2024-2025: FIFO, 2026+: HIFO", result.stdout + result.stderr)
        for plugin in _PER_WALLET_PLUGINS:
            with self.subTest(plugin=plugin.name.lower()):
                file_name = Path(f"{_PER_WALLET_DATASET}_mixed_{plugin.name.lower()}.ods")
                diff = ods_diff(GOLDEN_PATH / Path("us") / file_name, output_dir / file_name, generate_ascii_representation=False)
                self.assertFalse(diff, msg=diff)


# R22 of the second review of eprbell/rp2#155 (follow-up): every sale, fee and transfer needs the accounting method of its tax year, so one in a
# year before the first entry of the accounting_methods section is reported before any computation, with the asset, the transaction and the
# first year. Before, the computation stopped with "Internal error: no accounting method assigned for year 2020". Purchases don't take coins
# from lots, so they can be in earlier years. In test_data all transactions are in 2020 and 2021: B1 has only purchases (2020), B2 also has
# sales in 2020.
class TestTransactionsBeforeTheFirstMethod(unittest.TestCase):
    def _run(self, first_year: int, extra_arguments: List[str]) -> Tuple[int, str, List[str]]:
        output_dir = ROOT_PATH / Path("output") / Path(self.__module__) / Path(f"before_first_{first_year}_{'_'.join(extra_arguments)}")
        shutil.rmtree(output_dir, ignore_errors=True)
        output_dir.mkdir(parents=True)
        config_text = (CONFIG_PATH / Path("test_data.ini")).read_text(encoding="utf-8")
        config_path = output_dir / Path("config.ini")
        config_path.write_text(f"{config_text}\n[accounting_methods]\n{first_year} = fifo\n", encoding="utf-8")
        report_dir = output_dir / Path("reports")
        arguments = ["rp2_us", "-n", *extra_arguments, "-o", str(report_dir), "-p", "t_", str(config_path), str(INPUT_PATH / Path("test_data.ods"))]
        result = run(arguments, check=False, capture_output=True, text=True)
        # The reports, without the lock file of the runs that move their reports into the directory (see StagedOutput).
        reports: List[str] = sorted(path.name for path in report_dir.glob("*.ods"))
        return result.returncode, result.stdout + result.stderr, reports

    def test_sale_before_the_first_method(self) -> None:
        returncode, output, reports = self._run(2021, ["-a", "B2"])
        self.assertNotEqual(returncode, 0)
        self.assertIn(
            "B2: the OutTransaction of 2020-01-11 11:15:00+00:00 (row 16) is in tax year 2020, which has no accounting method: the "
            "accounting_methods section of the configuration file starts in 2021 (add an entry for 2020 or earlier)",
            output,
        )
        self.assertNotIn("Internal error", output)
        no_reports: List[str] = []
        self.assertEqual(reports, no_reports)

    def test_purchases_before_the_first_method(self) -> None:
        returncode, output, reports = self._run(2021, ["-a", "B1"])
        self.assertEqual(returncode, 0, msg=output)
        self.assertEqual(len(reports), 3, msg=str(reports))

    def test_first_method_in_the_year_of_the_first_sale(self) -> None:
        returncode, output, reports = self._run(2020, [])
        self.assertEqual(returncode, 0, msg=output)
        self.assertEqual(len(reports), 3, msg=str(reports))


# In the US per-wallet application starts in 2025 (the switch), but the accounting_methods section can start later: only a year in which
# something is sold or moved needs a method (see TestTransactionsBeforeTheFirstMethod). Before the fix, a configuration with only
# "2026 = fifo" stopped with "Internal error: no accounting method assigned for year 2025", even when nothing was sold or moved in 2025,
# because the switch looked up the method of its first year. The example: 1 B1 bought for $100 on Coinbase and sold for $150 on February
# 10th, 2026. It's bought on January 10th, 2026, or on January 10th, 2024: then it's held at the switch (opening inventory) and assigned
# to Coinbase there. Either way the sale has a gain of $50, with "2026 = fifo" as with "2025 = fifo".
class TestFirstMethodAfterTheSwitch(unittest.TestCase):
    def _run(self, name: str, purchase_timestamp: str, sale_timestamp: str, first_year: int) -> RP2Run:
        output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path(f"{name}_{first_year}")
        purchase: InputRow = [purchase_timestamp, "Coinbase", "Bob", "", "", "Buy", "B1", 1.0, 100.0, "", "", "", "b1", ""]
        sale: InputRow = [sale_timestamp, "Coinbase", "Bob", "", "", "Sell", "B1", 1.0, 150.0, 0.0, "", "", "s1", ""]
        country_section: str = f"{US_COUNTRY_SECTION}\n[accounting_methods]\n{first_year} = fifo\n"
        return run_rp2(output_dir, [purchase], [sale], [], command=["rp2_us"], country_section=country_section)

    # Runs the example with "2026 = fifo" and with "2025 = fifo": both write the given reports and report the sale with the given acquisition
    # date. Nothing is sold or moved in 2025, so the method of 2025 changes nothing: the reports of the two runs are the same.
    def _check_sale(self, name: str, purchase_timestamp: str, acquisition_date: str, report_names: List[str]) -> None:
        want: Dict[str, List[List[str]]] = {
            "Capital Gains": [["1.0", "B1", acquisition_date, "02/10/2026", "150.0", "100.0", "50.0"]],
            "Investment Expenses": [],
        }
        run_results: List[RP2Run] = []
        for first_year in (2026, 2025):
            run_result = self._run(name, purchase_timestamp, "2026-02-10T12:00Z", first_year)
            self.assertEqual(run_result.returncode, 0, msg=run_result.output)
            want_files: List[str] = sorted(f"{run_result.prefix}fifo_{report_name}.ods" for report_name in report_names)
            got_files: List[str] = sorted(path.name for path in run_result.report_dir.glob("*.ods"))
            self.assertEqual(got_files, want_files)
            self.assertEqual(get_disposals(run_result), want)
            run_results.append(run_result)
        for report_name in report_names:
            with self.subTest(report=report_name):
                diff = ods_diff(run_results[0].get_report_path(report_name), run_results[1].get_report_path(report_name), generate_ascii_representation=False)
                self.assertFalse(diff, msg=diff)

    def test_without_opening_inventory(self) -> None:
        self._check_sale("without_opening_inventory", "2026-01-10T12:00Z", "01/10/2026", ["open_positions", "rp2_full_report", "tax_report_us"])

    # The unit held at the switch is assigned to Coinbase there, so there is an opening allocation report too.
    def test_with_opening_inventory(self) -> None:
        self._check_sale(
            "with_opening_inventory", "2024-01-10T12:00Z", "01/10/2024", ["open_positions", "opening_allocation", "rp2_full_report", "tax_report_us"]
        )

    # A sale in 2025 still needs a method for 2025: with only "2026 = fifo" it's reported before any computation, with its row.
    def test_sale_in_the_switch_year_without_its_method(self) -> None:
        run_result = self._run("sale_in_2025", "2024-01-10T12:00Z", "2025-06-10T12:00Z", 2026)
        self.assertNotEqual(run_result.returncode, 0)
        self.assertIn(
            "B1: the OutTransaction of 2025-06-10 12:00:00+00:00 (row 7) is in tax year 2025, which has no accounting method: the "
            "accounting_methods section of the configuration file starts in 2026 (add an entry for 2025 or earlier)",
            run_result.output,
        )
        self.assertNotIn("Internal error", run_result.output)


# A transfer of the whole B1 lot from Coinbase to Kraken: crypto_received below 1 means a fee.
def _transfer(timestamp: str, crypto_received: float) -> InputRow:
    return [timestamp, "Coinbase", "Bob", "Kraken", "Bob", "", "B1", 1.0, 120.0, "", crypto_received, "", "t1", ""]


# C03 of the third review of eprbell/rp2#155: in universal application a transfer without a fee takes no coins from lots, so it needs no
# accounting method and can be in a year before the first entry of the accounting_methods section, as in RP2 1.7.2. Before the fix it was
# rejected like a sale (see TestTransactionsBeforeTheFirstMethod). A transfer with a fee still needs the method of its year, because its fee is
# a disposal, and so does every transfer in per-wallet application, which moves lots from one wallet to the other: without the check, both
# would stop the computation with "Internal error: no accounting method assigned for year ...". The example: 1 B1 bought for $100 on
# Coinbase, moved to Kraken, and 0.5 B1 sold there for $150.
class TestTransfersBeforeTheFirstMethod(unittest.TestCase):
    def _run(self, name: str, purchase_timestamp: str, transfer: InputRow, sale_timestamp: str, sections: str) -> RP2Run:
        output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path(f"transfer_{name}")
        purchase: InputRow = [purchase_timestamp, "Coinbase", "Bob", "", "", "Buy", "B1", 1.0, 100.0, "", "", "", "b1", ""]
        sale: InputRow = [sale_timestamp, "Kraken", "Bob", "", "", "Sell", "B1", 0.5, 150.0, 0.0, "", "", "s1", ""]
        return run_rp2(output_dir, [purchase], [sale], [transfer], command=["rp2_us"], country_section=sections)

    # A rejected run stops before any computation, with the given error, and writes no report.
    def _check_rejected(self, run_result: RP2Run, error: str) -> None:
        self.assertNotEqual(run_result.returncode, 0)
        self.assertIn(error, run_result.output)
        self.assertNotIn("Internal error", run_result.output)
        reports: List[str] = sorted(path.name for path in run_result.report_dir.glob("*.ods"))
        no_reports: List[str] = []
        self.assertEqual(reports, no_reports)

    # The review's example: the purchase on January 10th, 2020, the transfer without a fee on June 10th, 2020, and the sale on March 10th, 2021.
    # It runs with "2021 = fifo" as with "2020 = fifo": nothing in 2020 takes coins from lots, so the method of 2020 changes nothing, and the
    # reports of the two runs are the same. The sale has a gain of $25: 0.5 B1 sold for $75, bought for $50.
    def test_transfer_without_a_fee(self) -> None:
        want: Dict[str, List[List[str]]] = {
            "Capital Gains": [["0.5", "B1", "01/10/2020", "03/10/2021", "75.0", "50.0", "25.0"]],
            "Investment Expenses": [],
        }
        run_results: List[RP2Run] = []
        for first_year in (2021, 2020):
            run_result = self._run(
                f"without_fee_{first_year}",
                "2020-01-10T12:00Z",
                _transfer("2020-06-10T12:00Z", 1.0),
                "2021-03-10T12:00Z",
                f"\n[accounting_methods]\n{first_year} = fifo\n",
            )
            self.assertEqual(run_result.returncode, 0, msg=run_result.output)
            self.assertEqual(get_disposals(run_result), want)
            run_results.append(run_result)
        for report_name in ("open_positions", "rp2_full_report", "tax_report_us"):
            with self.subTest(report=report_name):
                diff = ods_diff(run_results[0].get_report_path(report_name), run_results[1].get_report_path(report_name), generate_ascii_representation=False)
                self.assertFalse(diff, msg=diff)

    # The same transfer with a fee of 0.1 B1 still needs the method of 2020: its fee is a disposal, which takes coins from lots.
    def test_transfer_with_a_fee(self) -> None:
        run_result = self._run(
            "with_fee", "2020-01-10T12:00Z", _transfer("2020-06-10T12:00Z", 0.9), "2021-03-10T12:00Z", "\n[accounting_methods]\n2021 = fifo\n"
        )
        self._check_rejected(
            run_result,
            "B1: the IntraTransaction of 2020-06-10 12:00:00+00:00 (row 11), whose fee is a disposal, is in tax year 2020, which has no accounting "
            "method: the accounting_methods section of the configuration file starts in 2021 (add an entry for 2020 or earlier)",
        )

    # In per-wallet application (from 2025 in the US) a transfer without a fee needs the method of its year too, to choose the lots it moves:
    # the purchase on January 10th, 2024, the transfer on June 10th, 2025, the sale on March 10th, 2026 and "2026 = fifo".
    def test_transfer_without_a_fee_in_per_wallet_application(self) -> None:
        run_result = self._run(
            "per_wallet",
            "2024-01-10T12:00Z",
            _transfer("2025-06-10T12:00Z", 1.0),
            "2026-03-10T12:00Z",
            f"{US_COUNTRY_SECTION}\n[accounting_methods]\n2026 = fifo\n",
        )
        self._check_rejected(
            run_result,
            "B1: the IntraTransaction of 2025-06-10 12:00:00+00:00 (row 11), which moves lots between wallets in per-wallet application (from 2025), "
            "is in tax year 2025, which has no accounting method: the accounting_methods section of the configuration file starts in 2026 (add an "
            "entry for 2025 or earlier)",
        )


if __name__ == "__main__":
    unittest.main()
