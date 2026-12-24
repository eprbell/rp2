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

# R06 of the second review of eprbell/rp2#155 (N8): a run logs its tax time zone and where the time zone data comes from, or, without a
# tax time zone, that the date of each transaction is the date of its timestamp. The US plugin also warns then: before, a US report that
# ends before 2025 without the timezone field of the country.us section used the offset of each timestamp without saying it. The example:
# 1 B1 bought in 2023 and sold at 2024-01-01T03:00:00Z, which is on January 1st, 2024 in UTC and on December 31st, 2023 in New York, in
# reports that end on December 31st, 2024.

import shutil
import tempfile
import unittest
import zoneinfo
from importlib.metadata import version
from pathlib import Path
from typing import Dict, List, Optional

from input_file_common import ROOT_PATH, InputRow, RP2Run, run_rp2
from ods_diff import read_sheet_rows

from rp2.per_wallet_configuration import get_timezone_data_source

_PURCHASE: InputRow = ["2023-06-01T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 1.0, 100.0, "", "", "", "b1", ""]
_SALE: InputRow = ["2024-01-01T03:00:00Z", "Coinbase", "Bob", "", "", "Sell", "B1", 1.0, 200.0, 0.0, "", "", "s1", ""]
_NO_TAX_TIMEZONE: str = "INFO: Tax time zone: none (the date of each transaction is the date of its timestamp, in the time zone of the timestamp)"
_US_WARNING: str = (
    "WARNING: No tax time zone: the timezone field of the country.us section of the configuration file isn't set, so the date of each "
    "transaction is the date of its timestamp, in the time zone of the timestamp (e.g. 2024-01-01T03:00:00Z is on January 1st, 2024, but on "
    "December 31st, 2023 in New York). Set timezone to your time zone (e.g. America/New_York) to compute dates, tax years and holding periods "
    "in it (see docs/input_files.md)"
)


class TestTaxTimezone(unittest.TestCase):
    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name

    def _run(self, name: str, command: List[str], country_section: str, environment: Optional[Dict[str, str]] = None) -> RP2Run:
        output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path(name)
        return run_rp2(
            output_dir,
            [_PURCHASE],
            [_SALE],
            [],
            per_wallet=bool(country_section),
            command=command,
            environment=environment,
            country_section=country_section,
        )

    # The date of the sale in the US tax report (Capital Gains sheet), e.g. 01/01/2024.
    @staticmethod
    def _sale_dates(run_result: RP2Run) -> List[str]:
        rows: List[List[str]] = read_sheet_rows(run_result.get_report_path("tax_report_us"), "Capital Gains") or []
        return [row[3] for row in rows if len(row) > 3 and row[1] == "B1"]

    # A US report that ends in 2024 without a tax time zone: the sale is on January 1st, 2024, and RP2 says why and warns.
    def test_us_report_without_tax_timezone(self) -> None:
        run_result = self._run("us_without_tax_timezone", ["rp2_us", "-m", "fifo", "-t", "2024-12-31"], "")
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        self.assertIn(_NO_TAX_TIMEZONE, run_result.output)
        self.assertIn(_US_WARNING, run_result.output)
        want_dates: List[str] = ["01/01/2024"]
        self.assertEqual(self._sale_dates(run_result), want_dates)

    # The same report with the tax time zone of New York: the sale is on December 31st, 2023, and the log names the time zone and its data.
    def test_us_report_with_tax_timezone(self) -> None:
        run_result = self._run("us_with_tax_timezone", ["rp2_us", "-m", "fifo", "-t", "2024-12-31"], "\n[country.us]\ntimezone = America/New_York\n")
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        self.assertIn(f"INFO: Tax time zone: America/New_York (time zone data: {get_timezone_data_source('America/New_York')})", run_result.output)
        self.assertNotIn("Tax time zone: none", run_result.output)
        self.assertNotIn("WARNING: No tax time zone", run_result.output)
        want_dates: List[str] = ["12/31/2023"]
        self.assertEqual(self._sale_dates(run_result), want_dates)

    # The warning is the US plugin's: another country (here the generic one, which has no tax time zone setting) only logs the fact.
    def test_other_country_without_tax_timezone(self) -> None:
        generic_environment: Dict[str, str] = {"CURRENCY_CODE": "eur", "LONG_TERM_CAPITAL_GAINS": "365"}
        run_result = self._run("generic_without_tax_timezone", ["rp2_generic", "-m", "fifo", "-t", "2024-12-31"], "", generic_environment)
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        self.assertIn(_NO_TAX_TIMEZONE, run_result.output)
        self.assertNotIn("WARNING: No tax time zone", run_result.output)


# Where the time zone data comes from: the first directory of zoneinfo.TZPATH that has a file for the time zone (the system database), with
# the version in its own files, or else the tzdata package, with its version.
class TestTimezoneDataSource(unittest.TestCase):
    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name
        self.addCleanup(zoneinfo.reset_tzpath)
        self._directory: Path = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self._directory, True)

    # A time zone database directory with a file for America/New_York, and the given version files.
    def _database(self, name: str, tzdata_zi: str = "", version_file: str = "") -> Path:
        result: Path = self._directory / Path(name)
        (result / Path("America")).mkdir(parents=True)
        (result / Path("America") / Path("New_York")).write_bytes(b"TZif")
        if tzdata_zi:
            (result / Path("tzdata.zi")).write_text(tzdata_zi, encoding="utf-8")
        if version_file:
            (result / Path("+VERSION")).write_text(version_file, encoding="utf-8")
        return result

    def test_system_database(self) -> None:
        empty: Path = self._directory / Path("empty")
        empty.mkdir()
        with_tzdata_zi: Path = self._database("with_tzdata_zi", tzdata_zi="# version 2099z\n# Some zone data\n")
        with_version_file: Path = self._database("with_version_file", version_file="2098a\n")
        without_version: Path = self._database("without_version")
        # The first directory that has the time zone is the one used: the empty one is skipped.
        zoneinfo.reset_tzpath(to=[str(empty), str(with_tzdata_zi), str(with_version_file)])
        self.assertEqual(get_timezone_data_source("America/New_York"), f"system time zone database in {with_tzdata_zi}, version 2099z")
        zoneinfo.reset_tzpath(to=[str(with_version_file)])
        self.assertEqual(get_timezone_data_source("America/New_York"), f"system time zone database in {with_version_file}, version 2098a")
        zoneinfo.reset_tzpath(to=[str(without_version)])
        self.assertEqual(get_timezone_data_source("America/New_York"), f"system time zone database in {without_version}, version unknown")

    # Without system data for the time zone (e.g. on Windows), the tzdata package, which is a dependency of RP2.
    def test_tzdata_package(self) -> None:
        zoneinfo.reset_tzpath(to=[])
        iana_version: str = getattr(__import__("tzdata"), "IANA_VERSION")
        self.assertEqual(get_timezone_data_source("America/New_York"), f"tzdata package {version('tzdata')} (IANA {iana_version})")


if __name__ == "__main__":
    unittest.main()
