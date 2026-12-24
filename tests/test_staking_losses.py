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

# R18 of the second review of eprbell/rp2#155: RP2 records a staking loss (e.g. coins that the protocol takes away from a node that stays
# offline too long) as an out-transaction of type STAKING. An in-transaction of type STAKING must add units, like every in-transaction:
# one with a negative or zero crypto_in stops rp2_us when it reads the input, with an error that names the row and says how to record
# the loss. Since RP2 1.6.0 ("added negative staking (#119)" in the change log), rp2_us read such a row and its tax computation stopped
# later, with an error that didn't name the row: "Parameter 'taxable_event_amount' has non-positive value -1.00000000000" or, for zero,
# "Parameter 'crypto_amount' has zero value".
# The example of the review: buy 10 coins on Coinbase in 2024 (row 3 of the B1 sheet), then a STAKING in-transaction (row 4).

import unittest
from pathlib import Path
from typing import List

from input_file_common import ROOT_PATH, InputRow, RP2Run, run_rp2
from ods_diff import ReportCell, read_sheet_cells

_PURCHASE: InputRow = ["2024-01-01T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 10.0, 100.0, "", "", "", "i1", ""]


# A STAKING in-transaction of crypto_in coins on Coinbase, at $100 per coin.
def _staking(crypto_in: float) -> InputRow:
    return ["2024-02-01T15:00Z", "Coinbase", "Bob", "", "", "Staking", "B1", crypto_in, 100.0, "", "", "", "s1", ""]


class TestStakingLosses(unittest.TestCase):
    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name

    # Runs rp2_us with universal application (2024, no country section).
    def _run(self, name: str, in_rows: List[InputRow], out_rows: List[InputRow]) -> RP2Run:
        output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path(name)
        return run_rp2(output_dir, in_rows, out_rows, [], per_wallet=False)

    # A STAKING in-transaction of -1 or 0 coins stops rp2_us while it reads the input, before the computation starts ("Processing B1"),
    # with an error that names the row and points to the out-transaction of type STAKING.
    def test_staking_in_transaction_must_add_units(self) -> None:
        for crypto_in, shown in ((-1.0, "-1"), (0.0, "0")):
            with self.subTest(crypto_in=crypto_in):
                run_result = self._run(f"staking_in_{shown}", [_PURCHASE, _staking(crypto_in)], [])
                self.assertEqual(run_result.returncode, 1, msg=run_result.output)
                self.assertIn(
                    "B1 InTransaction (2024-02-01 15:00:00+00:00, id 4): the STAKING in-transaction in row 4 of the B1 input sheet (unique id "
                    f"s1) has crypto_in {shown}, which is not supported: an in-transaction must add units. Record a staking loss as an "
                    "out-transaction of type STAKING",
                    run_result.output,
                )
                self.assertNotIn("Processing B1", run_result.output)

    # Staking income of 1 coin, then a staking loss of 0.5 coins recorded as an out-transaction of type STAKING, when a coin is worth $80:
    # the Staking sheet of tax_report_us has the income ($100) and the loss, whose coins come from the purchase (FIFO), so they're worth
    # $40 and cost $50, a $10 loss. As before: only negative and zero STAKING in-transactions changed.
    def test_staking_income_and_loss(self) -> None:
        run_result = self._run(
            "staking_income_and_loss",
            [_PURCHASE, _staking(1.0)],
            [["2024-03-01T15:00Z", "Coinbase", "Bob", "", "", "Staking", "B1", 0.5, 80.0, 0.0, "", "", "o1", ""]],
        )
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        rows: List[List[ReportCell]] = read_sheet_cells(run_result.get_report_path("tax_report_us"), "Staking") or []
        # Amount, acquisition date, date, value, cost basis, gain or loss, type and unique id of each row.
        staking: List[List[str]] = [[cells[column].text for column in (0, 2, 3, 4, 5, 8, 9, 13)] for cells in rows if len(cells) > 13 and cells[1].text == "B1"]
        want_staking: List[List[str]] = [
            ["1.0", "", "02/01/2024", "100.0", "", "100.0", "IN / STAKING", "s1"],
            ["0.5", "01/01/2024", "03/01/2024", "40.0", "50.0", "-10.0", "OUT / STAKING", "o1"],
        ]
        self.assertEqual(staking, want_staking)


if __name__ == "__main__":
    unittest.main()
