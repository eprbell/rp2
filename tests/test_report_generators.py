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

# R10 of the second review of eprbell/rp2#155: the generators field of the general section of the configuration chooses the reports. Before,
# RP2 looked for a section named generators instead of the field, so the field was ignored (e.g. generators = open_positions still wrote all
# the reports), and a misspelled field (e.g. generatorz) was accepted (INPUT-12). Now the field is read, a generator can be named like in
# the defaults of the country (e.g. us.tax_report_us) or by its short name (e.g. tax_report_us), an unknown generator is an error that lists
# the available ones, and so is an unknown field of the general section.
# The example: 1 B1 bought on Coinbase on June 1st, 2024, in reports that end on March 1st, 2025 (after the switch to per-wallet
# application, so that the opening allocation report can be written too).

import unittest
from pathlib import Path
from typing import List

from input_file_common import ROOT_PATH, InputRow, RP2Run, run_rp2

_B1_PURCHASE: InputRow = ["2024-06-01T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 1.0, 100.0, "", "", "", "b1", ""]


class TestReportGenerators(unittest.TestCase):
    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name

    # Runs rp2_us with the given general fields added to the configuration.
    def _run(self, name: str, general_fields: str) -> RP2Run:
        output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path(name)
        return run_rp2(output_dir, [_B1_PURCHASE], [], [], command=["rp2_us", "-m", "fifo", "-t", "2025-03-01"], general_fields=general_fields)

    # The reports written by a run, without the prefix and the method (e.g. open_positions). The output directory also has the lock file of
    # the runs that move their reports there (see StagedOutput), which isn't a report.
    @staticmethod
    def _reports(run_result: RP2Run) -> List[str]:
        if not run_result.report_dir.exists():
            return []
        prefix: str = f"{run_result.prefix}fifo_"
        return sorted(path.name[len(prefix) : -len(".ods")] for path in run_result.report_dir.glob("*.ods"))

    # Without the field, the default reports of the country.
    def test_default_reports(self) -> None:
        run_result = self._run("default", "")
        self.assertEqual(run_result.returncode, 0, msg=run_result.output)
        want_reports: List[str] = ["open_positions", "opening_allocation", "rp2_full_report", "tax_report_us"]
        self.assertEqual(self._reports(run_result), want_reports)

    # Only the reports of the field: before the fix, every run wrote the four reports.
    def test_selected_reports(self) -> None:
        for name, field, want_reports in [
            ("one", "generators = open_positions\n", ["open_positions"]),
            ("short_name", "generators = tax_report_us, opening_allocation\n", ["opening_allocation", "tax_report_us"]),
            ("default_names", "generators = us.tax_report_us, rp2_full_report\n", ["rp2_full_report", "tax_report_us"]),
            ("module_name", "generators = rp2.plugin.report.us.tax_report_us\n", ["tax_report_us"]),
        ]:
            with self.subTest(name=name):
                run_result = self._run(name, field)
                self.assertEqual(run_result.returncode, 0, msg=run_result.output)
                self.assertEqual(self._reports(run_result), want_reports)

    # An unknown generator, or one of another country, is an error that lists the available ones, and no report is written.
    def test_unknown_generator(self) -> None:
        for name, generator in [("misspelled", "tax_report_uss"), ("other_country", "jp.tax_report_jp"), ("not_a_generator", "abstract_ods_generator")]:
            with self.subTest(name=name):
                run_result = self._run(name, f"generators = open_positions, {generator}\n")
                self.assertNotEqual(run_result.returncode, 0)
                self.assertIn(
                    f"unknown report generator '{generator}' in field 'generators' of section 'general' (available for rp2_us: open_positions, "
                    "opening_allocation, rp2_full_report, us.tax_report_us)",
                    run_result.output,
                )
                no_reports: List[str] = []
                self.assertEqual(self._reports(run_result), no_reports)

    # A misspelled field of the general section is an error (INPUT-12): before the fix, generatorz was ignored and every report was written.
    def test_unknown_general_field(self) -> None:
        run_result = self._run("misspelled_field", "generatorz = open_positions\n")
        self.assertNotEqual(run_result.returncode, 0)
        self.assertIn("invalid field 'generatorz' in section 'general' (its fields are: assets, exchanges, generators, holders)", run_result.output)
        no_reports: List[str] = []
        self.assertEqual(self._reports(run_result), no_reports)


if __name__ == "__main__":
    unittest.main()
