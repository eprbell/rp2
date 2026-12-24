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

# Shared helpers of the tests of linked exchanges (see linked_exchange.py): an input with a sheet for each asset, whose IN and OUT tables
# have the columns of linked exchanges, the runner of an RP2 command on it, and the readers of its reports. Rows are built with buy(), sell()
# and fee().

import os
import shutil
from datetime import date
from pathlib import Path
from subprocess import CompletedProcess, run
from typing import Dict, List, NamedTuple, Optional, Sequence, Union

from input_file_common import RP2Run
from ods_diff import read_sheet_rows, write_ods_input

from rp2.abstract_country import AbstractCountry, ExchangeCostTreatment
from rp2.configuration import Configuration
from rp2.input_data import InputData
from rp2.ods_parser import open_ods, parse_ods
from rp2.plugin.country.us import US

# A row of the input: text and numbers.
InputRow = List[Union[str, float]]

# The columns of the IN table: the 14 of input_file_common.py, then crypto_fee, exchange_out_asset, exchange_out_unique_id and withholding.
# The OUT table has fiat_fee (a cash fee of a sale), exchange_out_asset and exchange_out_unique_id in the same columns.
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
crypto_fee = 14
exchange_out_asset = 15
exchange_out_unique_id = 16
withholding = 17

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
fiat_fee = 11
unique_id = 12
notes = 13
exchange_out_asset = 15
exchange_out_unique_id = 16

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
    "Type",
    "Asset",
    "Crypto In",
    "Spot Price",
    "In No Fee",
    "In With Fee",
    "Fiat Fee",
    "Unique ID",
    "Notes",
    "Crypto Fee",
    "Exchange Out Asset",
    "Exchange Out Unique ID",
    "Withholding",
]
OUT_HEADER: InputRow = [
    "Timestamp",
    "Exchange",
    "Holder",
    "",
    "",
    "Type",
    "Asset",
    "Crypto Out",
    "Spot Price",
    "Crypto Fee",
    "Out With Fee",
    "Fiat Fee",
    "Unique ID",
    "Notes",
    "",
    "Exchange Out Asset",
    "Exchange Out Unique ID",
    "",
]


# The IN and OUT rows of an asset.
class AssetRows(NamedTuple):
    in_rows: List[InputRow]
    out_rows: List[InputRow]


# A BUY of the given asset (crypto_in units at spot_price), with a cash fee (fiat_fee) or a crypto fee (crypto_fee), the link to the sale of
# an exchange (out_asset and out_unique_id), a withholding and notes, if given.
def buy(
    timestamp: str,
    asset: str,
    crypto_in: float,
    spot_price: float,
    unique_id: str,
    fiat_fee: Union[str, float] = "",
    crypto_fee: Union[str, float] = "",
    out_asset: str = "",
    out_unique_id: str = "",
    withholding: str = "",
    exchange: str = "Coinbase",
    transaction_type: str = "Buy",
    notes: str = "",
) -> InputRow:
    result: InputRow = [timestamp, exchange, "Bob", "", "", transaction_type, asset, crypto_in, spot_price, "", "", fiat_fee, unique_id, notes]
    result.extend([crypto_fee, out_asset, out_unique_id, withholding])
    return result


# A SELL of the given asset (crypto_out units at spot_price), with crypto_fee units of fee or a cash fee (fiat_fee), if given.
def sell(
    timestamp: str,
    asset: str,
    crypto_out: float,
    spot_price: float,
    unique_id: str,
    crypto_fee: float = 0.0,
    exchange: str = "Coinbase",
    fiat_fee: Union[str, float] = "",
) -> InputRow:
    return [timestamp, exchange, "Bob", "", "", "Sell", asset, crypto_out, spot_price, crypto_fee, "", fiat_fee, unique_id, "", "", "", "", ""]


# A FEE of crypto_fee units of the given asset, linked to the sale of an exchange (out_asset and out_unique_id), if given.
def fee(timestamp: str, asset: str, crypto_fee: float, spot_price: float, unique_id: str, out_asset: str = "", out_unique_id: str = "") -> InputRow:
    return [timestamp, "Coinbase", "Bob", "", "", "Fee", asset, 0.0, spot_price, crypto_fee, "", "", unique_id, "", "", out_asset, out_unique_id, ""]


# Empties output_dir and writes there the input (a sheet for each asset, with its IN and OUT rows) and the configuration, with country_section.
# Returns the paths of the configuration and of the input.
def write_input(output_dir: Path, asset_2_rows: Dict[str, AssetRows], country_section: str = US_COUNTRY_SECTION) -> List[Path]:
    shutil.rmtree(output_dir, ignore_errors=True)
    output_dir.mkdir(parents=True)
    sheets: Dict[str, List[InputRow]] = {}
    for asset, rows in asset_2_rows.items():
        sheet: List[InputRow] = [["IN"], IN_HEADER, *rows.in_rows, ["TABLE END"]]
        if rows.out_rows:
            sheet.extend([["OUT"], OUT_HEADER, *rows.out_rows, ["TABLE END"]])
        sheets[asset] = sheet
    input_path: Path = output_dir / Path("input.ods")
    write_ods_input(input_path, sheets)
    configuration_path: Path = output_dir / Path("config.ini")
    general_section: str = f"[general]\nassets = {', '.join(asset_2_rows)}\nexchanges = Coinbase, Kraken\nholders = Bob\n"
    configuration_path.write_text(general_section + HEADER_SECTIONS + country_section, encoding="utf-8")
    return [configuration_path, input_path]


# Writes the input in output_dir (see write_input()), then runs command (e.g. ["rp2_us", "-m", "fifo"]) on it, with the given environment
# variables added to those of the test. The reports are in output_dir/reports, with the name of output_dir as prefix.
def run_rp2_on(
    output_dir: Path,
    asset_2_rows: Dict[str, AssetRows],
    command: Sequence[str] = ("rp2_us", "-m", "fifo"),
    country_section: str = US_COUNTRY_SECTION,
    environment: Optional[Dict[str, str]] = None,
) -> RP2Run:
    configuration_path, input_path = write_input(output_dir, asset_2_rows, country_section)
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


# Writes the input in output_dir (see write_input()), then reads it with the given country, as RP2 does: the input data of each asset.
def read_input_data(output_dir: Path, asset_2_rows: Dict[str, AssetRows], country: AbstractCountry) -> Dict[str, InputData]:
    configuration_path, input_path = write_input(output_dir, asset_2_rows)
    configuration: Configuration = Configuration(str(configuration_path), country)
    input_file_handle: object = open_ods(configuration, str(input_path))
    return {asset: parse_ods(configuration, asset, input_file_handle) for asset in asset_2_rows}


# The sheets of the US tax report with disposals: sales, and fees.
TAX_REPORT_SHEETS: List[str] = ["Capital Gains", "Investment Expenses"]


# The disposals of the US tax report of run_result, by sheet: amount, asset, date acquired, date sold, proceeds, cost basis and gain or loss.
def get_disposals(run_result: RP2Run) -> Dict[str, List[List[str]]]:
    result: Dict[str, List[List[str]]] = {}
    for sheet in TAX_REPORT_SHEETS:
        rows: List[List[str]] = read_sheet_rows(run_result.get_report_path("tax_report_us"), sheet) or []
        result[sheet] = [row[:6] + row[8:9] for row in rows if len(row) > 1 and row[1] in ("B1", "B2", "B3")]
    return result


# The rows of the In-Out sheet of an asset in the full report of run_result with the given transaction type and unique id. Its columns include
# 5 (type), 7 (crypto in, or crypto out), 8 (crypto in running sum), 9-11 (fiat fee, fiat in no fee and fiat in with fee of an IN row), 14
# (unique id) and 15 (notes). The fee-only out-transaction that models the crypto fee of a purchase has the unique id of the purchase.
def get_full_report_rows(run_result: RP2Run, asset: str, transaction_type: str, unique_id: str) -> List[List[str]]:
    rows: List[List[str]] = read_sheet_rows(run_result.get_report_path("rp2_full_report"), f"{asset} In-Out") or []
    return [row for row in rows if len(row) > 14 and (row[5], row[14]) == (transaction_type, unique_id)]


# A country like the US, but with the treatment of the costs of exchanges that RP2 has without the links: a country plugin chooses it.
class USWithoutExchangeCostRule(US):
    def get_exchange_cost_treatment(self, tax_date: date) -> ExchangeCostTreatment:
        return ExchangeCostTreatment.ACQUISITION
