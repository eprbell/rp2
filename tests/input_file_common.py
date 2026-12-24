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

# Shared helpers of the tests that write an input file with a few transactions of one asset (B1) and run an RP2 command on it, e.g.
# rp2_us: the configuration, the header rows of the tables and the runner. The IN table has the fiat_in_no_fee and fiat_in_with_fee
# columns too, and the OUT table the crypto_out_with_fee column.

import os
import shutil
from pathlib import Path
from subprocess import CompletedProcess, run
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple, Union

from ods_diff import write_ods_input

ROOT_PATH: Path = Path(os.path.dirname(__file__)).parent.absolute()

# A row of the input: text and numbers.
InputRow = List[Union[str, float]]

GENERAL_SECTION: str = "[general]\nassets = B1\nexchanges = Coinbase, Kraken\nholders = Bob\n"
HEADER_SECTIONS: str = """
[in_header]
timestamp = 0
asset = 6
exchange = 1
holder = 2
transaction_type = 5
spot_price = 8
crypto_in = 7
fiat_in_no_fee = 9
fiat_in_with_fee = 10
fiat_fee = 11
unique_id = 12
notes = 13

[out_header]
timestamp = 0
asset = 6
exchange = 1
holder = 2
transaction_type = 5
spot_price = 8
crypto_out_no_fee = 7
crypto_fee = 9
crypto_out_with_fee = 10
unique_id = 12
notes = 13

[intra_header]
timestamp = 0
asset = 6
from_exchange = 1
from_holder = 2
to_exchange = 3
to_holder = 4
spot_price = 8
crypto_sent = 7
crypto_received = 10
unique_id = 12
notes = 13
"""
# Per-wallet application of the US (from 2025), with the dates in UTC.
US_COUNTRY_SECTION: str = "\n[country.us]\ntimezone = UTC\n"
IN_HEADER: InputRow = [
    "Timestamp",
    "Exchange",
    "Holder",
    "",
    "",
    "Transaction Type",
    "Asset",
    "Crypto In",
    "Spot Price",
    "USD In No Fee",
    "USD In With Fee",
    "USD Fee",
    "Unique ID",
    "Notes",
]
OUT_HEADER: InputRow = [
    "Timestamp",
    "Exchange",
    "Holder",
    "",
    "",
    "Transaction Type",
    "Asset",
    "Crypto Out No Fee",
    "Spot Price",
    "Crypto Fee",
    "Crypto Out With Fee",
    "",
    "Unique ID",
    "Notes",
]
INTRA_HEADER: InputRow = [
    "Timestamp",
    "From Exchange",
    "From Holder",
    "To Exchange",
    "To Holder",
    "",
    "Asset",
    "Crypto Sent",
    "Spot Price",
    "",
    "Crypto Received",
    "",
    "Unique ID",
    "Notes",
]


# The result of a run: its exit code and output, and the directory and the prefix of its reports.
class RP2Run(NamedTuple):
    returncode: int
    output: str
    report_dir: Path
    prefix: str

    # The path of a report computed with FIFO, by name (e.g. "open_positions").
    def get_report_path(self, report_name: str) -> Path:
        return self.report_dir / Path(f"{self.prefix}fifo_{report_name}.ods")


# Empties output_dir and writes there the input (a B1 sheet with the given IN, OUT and INTRA rows, and a sheet for each asset of
# other_asset_2_in_rows, with those IN rows) and the configuration, with general_fields added to the general section (e.g.
# "generators = open_positions\n") and country_section if per_wallet is True (e.g. to add an allocation rule to US_COUNTRY_SECTION).
# Returns the paths of the configuration and of the input.
def write_rp2_input(
    output_dir: Path,
    in_rows: List[InputRow],
    out_rows: List[InputRow],
    intra_rows: List[InputRow],
    per_wallet: bool = True,
    country_section: str = US_COUNTRY_SECTION,
    other_asset_2_in_rows: Optional[Dict[str, List[InputRow]]] = None,
    general_fields: str = "",
) -> Tuple[Path, Path]:
    shutil.rmtree(output_dir, ignore_errors=True)
    output_dir.mkdir(parents=True)
    rows: List[InputRow] = [["IN"], IN_HEADER, *in_rows, ["TABLE END"]]
    if out_rows:
        rows.extend([["OUT"], OUT_HEADER, *out_rows, ["TABLE END"]])
    if intra_rows:
        rows.extend([["INTRA"], INTRA_HEADER, *intra_rows, ["TABLE END"]])
    input_path: Path = output_dir / Path("input.ods")
    asset_2_rows: Dict[str, List[InputRow]] = {"B1": rows}
    for asset, asset_in_rows in (other_asset_2_in_rows or {}).items():
        asset_2_rows[asset] = [["IN"], IN_HEADER, *asset_in_rows, ["TABLE END"]]
    write_ods_input(input_path, asset_2_rows)
    configuration_path: Path = output_dir / Path("config.ini")
    general_section: str = GENERAL_SECTION.replace("assets = B1", f"assets = {', '.join(asset_2_rows)}")
    configuration_path.write_text(general_section + general_fields + HEADER_SECTIONS + (country_section if per_wallet else ""), encoding="utf-8")
    return configuration_path, input_path


# Writes the input and the configuration in output_dir (see write_rp2_input()), then runs command (e.g. ["rp2_us", "-m", "fifo"]) on them,
# with the given environment variables added to those of the test, and returns the result. The reports are in output_dir/reports, with
# the name of output_dir as prefix.
def run_rp2(
    output_dir: Path,
    in_rows: List[InputRow],
    out_rows: List[InputRow],
    intra_rows: List[InputRow],
    per_wallet: bool = True,
    command: Sequence[str] = ("rp2_us", "-m", "fifo"),
    environment: Optional[Dict[str, str]] = None,
    country_section: str = US_COUNTRY_SECTION,
    other_asset_2_in_rows: Optional[Dict[str, List[InputRow]]] = None,
    general_fields: str = "",
) -> RP2Run:
    configuration_path, input_path = write_rp2_input(
        output_dir, in_rows, out_rows, intra_rows, per_wallet, country_section, other_asset_2_in_rows, general_fields
    )
    report_dir: Path = output_dir / Path("reports")
    prefix: str = f"{output_dir.name}_"
    result: CompletedProcess[str] = run(
        [*command, "-o", str(report_dir), "-p", prefix, str(configuration_path), str(input_path)],
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, **(environment or {})},
    )
    return RP2Run(result.returncode, result.stdout + result.stderr, report_dir, prefix)
