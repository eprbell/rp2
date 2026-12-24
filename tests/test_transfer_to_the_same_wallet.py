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

# C05 of the third review of eprbell/rp2#155: a wallet must hold what it sends, also when it sends to itself (the same exchange and holder).
# The review's example: a wallet that holds 1 B1 sends 5 to itself, with a fee of 0.01 (it receives 4.99). Per-wallet application rejected it,
# because the lots of the wallet don't have the 5 B1, but universal application accepted it and disposed of the fee: its balance check saw
# only the net change of the wallet (-0.01). Now both reject it, with an error that names the transfer (unless -n allows negative balances
# before the switch, as for any transfer). A transfer to the same wallet that the wallet can fund still works in both: only its fee is a
# disposal.

import unittest
from pathlib import Path
from typing import Dict, List

from input_file_common import ROOT_PATH, InputRow, RP2Run, run_rp2
from linked_exchange_common import get_disposals


class TestTransferToTheSameWallet(unittest.TestCase):
    # B1 bought for $100 on Coinbase on January 10th of the given year, and 5 B1 sent from Coinbase to Coinbase on June 10th, when B1 is worth
    # $120, with a fee of 0.01 B1. The US switch to per-wallet application is in 2025: 2024 uses universal application, 2025 per-wallet.
    def _run(self, name: str, year: int, purchase_amount: float, extra_arguments: List[str]) -> RP2Run:
        output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path(name)
        purchase: InputRow = [f"{year}-01-10T12:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", purchase_amount, 100.0, "", "", "", "b1", ""]
        transfer: InputRow = [f"{year}-06-10T12:00Z", "Coinbase", "Bob", "Coinbase", "Bob", "", "B1", 5.0, 120.0, "", 4.99, "", "t1", ""]
        return run_rp2(output_dir, [purchase], [], [transfer], command=["rp2_us", "-m", "fifo", *extra_arguments])

    # A rejected run stops with the given error and writes no report.
    def _check_rejected(self, run_result: RP2Run, error: str) -> None:
        self.assertNotEqual(run_result.returncode, 0)
        self.assertIn(error, run_result.output)
        reports: List[str] = sorted(path.name for path in run_result.report_dir.glob("*.ods"))
        no_reports: List[str] = []
        self.assertEqual(reports, no_reports)

    # The review's example in 2024 (universal application): the balance of Coinbase goes negative when it sends the 5 B1. Before the fix the
    # run succeeded.
    def test_unfunded_before_the_switch(self) -> None:
        self._check_rejected(
            self._run("unfunded_2024", 2024, 1.0, []),
            'B1 balance of account "Coinbase" (holder "Bob") went negative (-4.00000000000) on the following transaction (a transfer to the same '
            "wallet, which must hold the 5 B1 it sends, although it receives 4.99 back): IntraTransaction",
        )

    # The review's example in 2025 (per-wallet application): rejected as before the fix, because the lots of Coinbase don't have the 5 B1.
    def test_unfunded_after_the_switch(self) -> None:
        self._check_rejected(
            self._run("unfunded_2025", 2025, 1.0, []),
            "Insufficient balance on Account(exchange='Coinbase', holder='Bob') to send funds (missing 4.00000000000 of 5.00000000000 B1): IntraTransaction",
        )

    # -n allows negative balances before the switch, also for a transfer to the same wallet: the run succeeds, as before the fix.
    def test_unfunded_before_the_switch_with_negative_balances_allowed(self) -> None:
        run_result = self._run("unfunded_2024_n", 2024, 1.0, ["-n"])
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)

    # When Coinbase holds 10 B1 the transfer works in both applications, and only its fee is a disposal: 0.01 B1 worth $1.20, which cost $1.
    def test_funded(self) -> None:
        for year in (2024, 2025):
            with self.subTest(year=year):
                run_result = self._run(f"funded_{year}", year, 10.0, [])
                self.assertEqual(run_result.returncode, 0, msg=run_result.output)
                want: Dict[str, List[List[str]]] = {
                    "Capital Gains": [],
                    "Investment Expenses": [["0.01", "B1", f"01/10/{year}", f"06/10/{year}", "1.2", "1.0", "0.2"]],
                }
                self.assertEqual(get_disposals(run_result), want)


if __name__ == "__main__":
    unittest.main()
