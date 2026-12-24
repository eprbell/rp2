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

# The balances of the wallets use RP2's precision (13 decimals), like the lots, on both sides of the switch to per-wallet application: a
# wallet can't send or sell more than it holds by more than that. The example: 1 B1 bought on Coinbase, then a transfer of 1.00000000004
# B1 to Kraken (the input parser reads 11 decimals). The transfer is rejected, with an error that names it, in 2024 (universal application)
# as in 2025 (per-wallet application). Before, the balances used 10 decimals, so in 2024 the transfer was accepted: a report that ended in
# 2024 didn't stop, and a report that reached the switch stopped there because the units of the wallets (1.00000000004) didn't match those
# of the lots (1), with an error that didn't name the transfer.

import unittest
from pathlib import Path
from typing import List

from input_file_common import ROOT_PATH, InputRow, RP2Run, run_rp2


def _purchase(year: int) -> InputRow:
    return [f"{year}-03-01T12:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 1.0, 100.0, "", "", "", "b1", ""]


def _transfer(year: int, amount: float) -> InputRow:
    return [f"{year}-06-01T12:00Z", "Coinbase", "Bob", "Kraken", "Bob", "", "B1", amount, 100.0, "", amount, "", "t1", ""]


# The error of the transfer in 2024: the balance of Coinbase goes below zero by 0.00000000004 B1.
_NEGATIVE_BALANCE: str = 'B1 balance of account "Coinbase" (holder "Bob") went negative (-4E-11) on the following transaction: IntraTransaction'


class TestBalancePrecision(unittest.TestCase):
    def _run(self, name: str, year: int, amount: float, arguments: List[str]) -> RP2Run:
        output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path(name)
        return run_rp2(output_dir, [_purchase(year)], [], [_transfer(year, amount)], command=["rp2_us", "-m", "fifo", *arguments])

    # The transfer in 2024, in a report that ends in 2024 and in one that reaches the switch: both stop at the transfer.
    def test_over_send_before_the_switch(self) -> None:
        for name, arguments in (("before_the_switch_until_2024", ["-t", "2024-12-31"]), ("before_the_switch_until_2025", ["-t", "2025-03-01"])):
            with self.subTest(report_end=arguments[1]):
                run_result: RP2Run = self._run(name, 2024, 1.00000000004, arguments)
                self.assertNotEqual(run_result.returncode, 0)
                self.assertIn(_NEGATIVE_BALANCE, run_result.output)
                self.assertIn("unique_id=t1", run_result.output)
                self.assertNotIn("doesn't match unused lot amount", run_result.output)

    # The transfer in 2025 stops at the transfer too, as before.
    def test_over_send_after_the_switch(self) -> None:
        run_result: RP2Run = self._run("after_the_switch", 2025, 1.00000000004, [])
        self.assertNotEqual(run_result.returncode, 0)
        self.assertIn(
            "Insufficient balance on Account(exchange='Coinbase', holder='Bob') to send funds (missing 4E-11 of 1.00000000004 B1): IntraTransaction",
            run_result.output,
        )
        self.assertIn("unique_id=t1", run_result.output)

    # -n allows negative balances in the years of universal application: the transfer in 2024 is accepted in a report that ends in 2024.
    # Per-wallet application can't start from a wallet that holds less than nothing: a report that reaches the switch stops there, with the
    # wallet and its balance.
    def test_over_send_with_negative_balances_allowed(self) -> None:
        run_result: RP2Run = self._run("negative_balances_until_2024", 2024, 1.00000000004, ["-n", "-t", "2024-12-31"])
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        run_result = self._run("negative_balances_until_2025", 2024, 1.00000000004, ["-n", "-t", "2025-03-01"])
        self.assertNotEqual(run_result.returncode, 0)
        self.assertIn("Balance of Coinbase/Bob is negative (-4E-11) at the switch to per-wallet application", run_result.output)

    # Sending exactly what the wallet holds works on both sides of the switch.
    def test_transfer_of_the_whole_balance(self) -> None:
        for year in (2024, 2025):
            with self.subTest(year=year):
                run_result: RP2Run = self._run(f"whole_balance_{year}", year, 1.0, ["-t", "2025-03-01"])
                self.assertEqual(run_result.returncode, 0, msg=run_result.output)


if __name__ == "__main__":
    unittest.main()
