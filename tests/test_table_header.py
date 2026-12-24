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

# The row after the name of a table (IN, OUT or INTRA) is its header row (see docs/input_files.md). A table without a header row stops RP2:
# its first transaction is in the place of the header, and RP2 recognizes it because its amounts or price are numbers (header cells are the
# names of the columns). Before, a first transaction that couldn't be read (e.g. a STAKING with a negative amount, or a timestamp with a
# two-digit year) was taken for the header and skipped without a message, and only a first transaction that could be read was reported.

import shutil
import unittest
from pathlib import Path
from typing import Dict, List

from input_file_common import HEADER_SECTIONS, IN_HEADER, INTRA_HEADER, OUT_HEADER, ROOT_PATH, InputRow
from ods_diff import write_ods_input

from rp2.configuration import Configuration
from rp2.input_data import InputData
from rp2.ods_parser import open_ods, parse_ods
from rp2.plugin.country.us import US
from rp2.rp2_error import RP2ValueError
from rp2.transaction_set import TransactionSet

_PURCHASE: InputRow = ["2024-02-01T12:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 2.0, 100.0, "", "", "", "b1", ""]
_NEGATIVE_STAKING: InputRow = ["2024-01-05T12:00Z", "Coinbase", "Bob", "", "", "Staking", "B1", -1.0, 100.0, "", "", "", "s1", ""]
_TWO_DIGIT_YEAR: InputRow = ["24-01-05 12:00:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 1.0, 100.0, "", "", "", "b0", ""]
# The start of the error of a table whose first transaction is in the place of its header row (row 2: the table name is in row 1).
_NO_HEADER: str = "B1(2): Found data with no header: the row after the table name must be the header row, but this row has numbers in "


class TestTableHeader(unittest.TestCase):
    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name
        self._output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path(self._testMethodName)
        shutil.rmtree(self._output_dir, ignore_errors=True)
        self._output_dir.mkdir(parents=True)

    # Reads the B1 sheet with the given rows, as RP2 does.
    def _parse(self, rows: List[InputRow]) -> InputData:
        input_path: Path = self._output_dir / Path("input.ods")
        asset_2_rows: Dict[str, List[InputRow]] = {"B1": rows}
        write_ods_input(input_path, asset_2_rows)
        configuration_path: Path = self._output_dir / Path("config.ini")
        configuration_path.write_text("[general]\nassets = B1\nexchanges = Coinbase, Kraken\nholders = Bob\n" + HEADER_SECTIONS, encoding="utf-8")
        configuration: Configuration = Configuration(str(configuration_path), US())
        input_file_handle: object = open_ods(configuration, str(input_path))
        return parse_ods(configuration, "B1", input_file_handle)

    # An IN table without a header row, whose first transaction has an error of its own: the error says that the header row is missing, and
    # adds the error of the transaction. Before, the transaction was skipped and the input was read without it.
    def test_in_table_without_header(self) -> None:
        cases: Dict[str, InputRow] = {
            "the STAKING in-transaction in row 2 of the B1 input sheet (unique id s1) has crypto_in -1, which is not supported": _NEGATIVE_STAKING,
            "Parameter 'timestamp' value has a two-digit year": _TWO_DIGIT_YEAR,
        }
        for row_error, first_row in cases.items():
            with self.subTest(row_error=row_error):
                with self.assertRaises(RP2ValueError) as context:
                    self._parse([["IN"], first_row, _PURCHASE, ["TABLE END"]])
                message: str = str(context.exception)
                self.assertTrue(message.startswith(f"{_NO_HEADER}crypto_in and spot_price, so it's a transaction: add the header row above it. "))
                self.assertIn("This row also has an error: ", message)
                self.assertIn(row_error, message)

    # The amounts can also be text that reads as a number (e.g. "-1"): the row is a transaction all the same.
    def test_numbers_written_as_text(self) -> None:
        first_row: InputRow = [*_NEGATIVE_STAKING[:7], "-1", "100", *_NEGATIVE_STAKING[9:]]
        with self.assertRaises(RP2ValueError) as context:
            self._parse([["IN"], first_row, _PURCHASE, ["TABLE END"]])
        self.assertTrue(str(context.exception).startswith(f"{_NO_HEADER}crypto_in and spot_price, so it's a transaction"), msg=str(context.exception))

    # A first transaction without errors is reported as before ("Found data with no header"), now with the reason.
    def test_valid_first_transaction(self) -> None:
        with self.assertRaises(RP2ValueError) as context:
            self._parse([["IN"], _PURCHASE, ["TABLE END"]])
        self.assertEqual(str(context.exception), f"{_NO_HEADER}crypto_in and spot_price, so it's a transaction: add the header row above it")

    # OUT and INTRA tables: the same, with their amounts (an OUT table with an unknown transaction type, an INTRA table that receives more than
    # it sends).
    def test_out_and_intra_tables_without_header(self) -> None:
        sale: InputRow = ["2024-03-01T12:00Z", "Coinbase", "Bob", "", "", "Bogus", "B1", 1.0, 150.0, 0.0, "", "", "o1", ""]
        transfer: InputRow = ["2024-03-01T12:00Z", "Coinbase", "Bob", "Kraken", "Bob", "", "B1", 1.0, 150.0, "", 2.0, "", "t1", ""]
        cases: List[List[InputRow]] = [
            [["IN"], IN_HEADER, _PURCHASE, ["TABLE END"], ["OUT"], sale, ["TABLE END"]],
            [["IN"], IN_HEADER, _PURCHASE, ["TABLE END"], ["INTRA"], transfer, ["TABLE END"]],
        ]
        for rows, fields in zip(cases, ["crypto_out_no_fee, crypto_fee and spot_price", "crypto_sent, crypto_received and spot_price"]):
            with self.subTest(table=rows[4][0]):
                with self.assertRaises(RP2ValueError) as context:
                    self._parse(rows)
                message: str = str(context.exception)
                self.assertTrue(
                    message.startswith(
                        f"B1(6): Found data with no header: the row after the table name must be the header row, but this row "
                        f"has numbers in {fields}, so it's a transaction: add the header row above it. This row also has an "
                        "error: "
                    ),
                    msg=message,
                )

    # Tables with their header rows are read as before: the header rows hold the names of the columns.
    def test_tables_with_header(self) -> None:
        sale: InputRow = ["2024-03-01T12:00Z", "Coinbase", "Bob", "", "", "Sell", "B1", 1.0, 150.0, 0.0, "", "", "o1", ""]
        transfer: InputRow = ["2024-03-02T12:00Z", "Coinbase", "Bob", "Kraken", "Bob", "", "B1", 0.5, 150.0, "", 0.5, "", "t1", ""]
        input_data: InputData = self._parse(
            [["IN"], IN_HEADER, _PURCHASE, ["TABLE END"], ["OUT"], OUT_HEADER, sale, ["TABLE END"], ["INTRA"], INTRA_HEADER, transfer, ["TABLE END"]]
        )
        transaction_sets: List[TransactionSet] = [
            input_data.unfiltered_in_transaction_set,
            input_data.unfiltered_out_transaction_set,
            input_data.unfiltered_intra_transaction_set,
        ]
        counts: List[int] = [len(list(transaction_set)) for transaction_set in transaction_sets]
        want_counts: List[int] = [1, 1, 1]
        self.assertEqual(counts, want_counts)


if __name__ == "__main__":
    unittest.main()
