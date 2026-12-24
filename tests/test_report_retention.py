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

# R10 of the second review of eprbell/rp2#155: reports are never lost. A run writes its reports in a staging directory inside the output
# directory, and moves them into the output directory only when all of them are written (see StagedOutput): if a report can't be created,
# saved or moved into place, the output directory stays as it was. The opening allocation report can be part of the allocation records
# (e.g. in the US): a run never deletes or overwrites the one of an earlier run, and renames it with the time it was written. -p is a
# prefix of the file names, not a path.
# The example: 1 B1 bought on Coinbase on June 1st, 2024 (first input), and 2 more B1 bought there on September 1st, 2024 (second input,
# whose reports differ from those of the first). A run with -t 2025-03-01 reaches the switch to per-wallet application and writes the
# opening allocation report (all the B1 are allocated to Coinbase); a run with -t 2024-12-31 doesn't.

import errno
import os
import re
import shutil
import sys
import threading
import unittest
from contextlib import redirect_stderr
from datetime import datetime
from importlib import import_module
from io import StringIO
from pathlib import Path, PurePosixPath, PureWindowsPath
from subprocess import CompletedProcess, run
from typing import Any, Dict, List, Tuple
from unittest.mock import patch

import ezodf
from input_file_common import ROOT_PATH, InputRow, write_rp2_input
from ods_diff import read_sheet_rows, release_ezodf_documents

from rp2.abstract_report_generator import get_output_file_path
from rp2.logger import LOGGER
from rp2.plugin.country.us import rp2_entry
from rp2.plugin.report.opening_allocation import Generator as OpeningAllocationGenerator
from rp2.plugin.report.us.tax_report_us import Generator as TaxReportGenerator
from rp2.rp2_error import RP2RuntimeError, RP2ValueError
from rp2.staged_output import StagedOutput, _get_kept_file_path

_B1_PURCHASE: InputRow = ["2024-06-01T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 1.0, 100.0, "", "", "", "b1", ""]
_B1_SECOND_PURCHASE: InputRow = ["2024-09-01T15:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 2.0, 150.0, "", "", "", "b2", ""]
_REACHES_THE_SWITCH: List[str] = ["-t", "2025-03-01"]
_ENDS_BEFORE_THE_SWITCH: List[str] = ["-t", "2024-12-31"]
_PREFIX: str = "r10_"
_REPORTS: List[str] = [f"{_PREFIX}fifo_{report}.ods" for report in ("open_positions", "opening_allocation", "rp2_full_report", "tax_report_us")]
_ALLOCATION_REPORT: str = f"{_PREFIX}fifo_opening_allocation.ods"
_TAX_REPORT: str = f"{_PREFIX}fifo_tax_report_us.ods"
_OPEN_POSITIONS_REPORT: str = f"{_PREFIX}fifo_open_positions.ods"
_FULL_REPORT: str = f"{_PREFIX}fifo_rp2_full_report.ods"
# The time of the opening allocation report of an earlier run (local time): it's kept as r10_fifo_opening_allocation_2026-12-08_010203.ods.
_EARLIER_RUN_TIME: float = datetime(2026, 12, 8, 1, 2, 3).timestamp()
_KEPT_ALLOCATION_REPORT: str = f"{_PREFIX}fifo_opening_allocation_2026-12-08_010203.ods"
# The empty file that lets runs move their reports into the output directory one at a time (see StagedOutput.publish()): it stays there.
_LOCK_FILE: str = ".rp2_publish.lock"
# The document class of ezodf, whose save the tests make fail (the ezodf stub of the type checks doesn't have it), and its save.
_PACKAGED_DOCUMENT: Any = getattr(import_module("ezodf.document"), "PackagedDocument")
_ORIGINAL_SAVE: Any = _PACKAGED_DOCUMENT.save

# A program that runs rp2_us with the arguments that follow its first one, and ends it abruptly, like a killed run, at the step that its first
# argument names: os._exit() ends the process at once, without running the code that undoes the moves or removes the staging directory.
# The steps: "save:<name>" ends the run when it starts to save the report named <name> in the staging directory; "replaced:<name>" ends it
# right after it moves the report of an earlier run named <name> out of the output directory, into the .replaced_ directory of the staging
# directory (see StagedOutput.publish()).
_ABRUPT_RUN_PROGRAM: str = """
import os
import sys
from importlib import import_module
from pathlib import Path

step, name = sys.argv[1].split(":", 1)
if step == "save":
    document_class = getattr(import_module("ezodf.document"), "PackagedDocument")
    original_save = document_class.save

    def save(document, *args, **kwargs):
        if str(document.docname).endswith(name):
            os._exit(9)
        original_save(document, *args, **kwargs)

    document_class.save = save
else:
    original_replace = os.replace

    def replace(source, destination):
        original_replace(source, destination)
        if Path(destination).parent.name.startswith(".replaced_") and Path(destination).name == name:
            os._exit(9)

    os.replace = replace

from rp2.plugin.country.us import rp2_entry

sys.argv = sys.argv[2:]
rp2_entry()
"""


# Types a price in the Input sheet of an Open Positions report, like a user: in the row of the asset, over the placeholder "Enter asset value".
def _type_price(report_path: Path, asset: str, price: float) -> None:
    document: Any = ezodf.opendoc(str(report_path))
    for row in document.sheets["Input"].rows():
        if row[0].value == asset:
            row[1].set_value(price)
    document.save()
    release_ezodf_documents()


# The price of an asset in the Input sheet of an Open Positions report, as text: e.g. "105.5", or "Enter asset value" if none was typed.
def _get_price(report_path: Path, asset: str) -> str:
    rows: Any = read_sheet_rows(report_path, "Input")
    release_ezodf_documents()
    prices: List[str] = [row[1] for row in rows if row[0] == asset]
    return prices[0]


# Saves a report, except the tax report, whose save fails like on a full disk.
def _save_all_but_the_tax_report(document: Any) -> None:
    if str(document.docname).endswith("tax_report_us.ods"):
        raise OSError(28, "No space left on device (synthetic save failure)")
    _ORIGINAL_SAVE(document)


class TestReportRetention(unittest.TestCase):
    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name
        output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path(self._testMethodName)
        shutil.rmtree(output_dir, ignore_errors=True)
        self._report_dir: Path = output_dir / Path("reports")
        # The real os.replace, for the tests that make some moves fail.
        self._original_replace: Any = os.replace
        self._first_input: Tuple[Path, Path] = write_rp2_input(output_dir / Path("first_input"), [_B1_PURCHASE], [], [])
        self._second_input: Tuple[Path, Path] = write_rp2_input(output_dir / Path("second_input"), [_B1_PURCHASE, _B1_SECOND_PURCHASE], [], [])

    # Runs rp2_us on the given input (configuration and input file) in this process, so that a test can make a step fail, and returns its
    # exit code.
    def _run(self, input_paths: Tuple[Path, Path], arguments: List[str], prefix: str = _PREFIX) -> int:
        configuration_path, input_path = input_paths
        argv: List[str] = ["rp2_us", "-m", "fifo", *arguments, "-o", str(self._report_dir), "-p", prefix, str(configuration_path), str(input_path)]
        with patch.object(sys, "argv", argv):
            try:
                rp2_entry()
            except SystemExit as exc:
                return exc.code if isinstance(exc.code, int) else 1
        return 0

    # Runs rp2_us on the given input in another process, which ends abruptly at the given step (see _ABRUPT_RUN_PROGRAM).
    def _run_and_end_abruptly(self, input_paths: Tuple[Path, Path], arguments: List[str], step: str) -> CompletedProcess[str]:
        configuration_path, input_path = input_paths
        argv: List[str] = ["rp2_us", "-m", "fifo", *arguments, "-o", str(self._report_dir), "-p", _PREFIX, str(configuration_path), str(input_path)]
        return run([sys.executable, "-c", _ABRUPT_RUN_PROGRAM, step, *argv], check=False, cwd=ROOT_PATH, capture_output=True, text=True)

    # The files of the report directory and their contents (a directory, e.g. a staging directory left by a run, has no contents), except
    # the lock file, which stays there after the first run.
    def _snapshot(self) -> Dict[str, bytes]:
        return {path.name: path.read_bytes() if path.is_file() else b"" for path in sorted(self._report_dir.iterdir()) if path.name != _LOCK_FILE}

    # Moves a file, except the tax report of the earlier run, which can't be moved, like on Windows when it's open in a spreadsheet program.
    def _replace_all_but_the_earlier_tax_report(self, source: Any, destination: Any) -> None:
        if Path(source) == self._report_dir / Path(_TAX_REPORT):
            raise PermissionError(13, "Permission denied (synthetic: the file is open in another program)")
        self._original_replace(source, destination)

    # Moves a file, except to the place of the tax report in the report directory: the new tax report can't be moved into place, and the
    # earlier one can't be moved back.
    def _replace_all_but_to_the_tax_report(self, source: Any, destination: Any) -> None:
        if Path(destination) == self._report_dir / Path(_TAX_REPORT):
            raise PermissionError(13, "Permission denied (synthetic)")
        self._original_replace(source, destination)

    # The run writes its reports in a staging directory, moves them into the report directory and removes the staging directory. The empty
    # lock file stays.
    def test_reports_of_a_run(self) -> None:
        with self.assertLogs(LOGGER, level="INFO") as logs:
            self.assertEqual(self._run(self._first_input, _REACHES_THE_SWITCH), 0)
        self.assertEqual(list(self._snapshot()), _REPORTS)
        self.assertEqual((self._report_dir / Path(_LOCK_FILE)).read_bytes(), b"")
        for report in _REPORTS:
            self.assertIn(f"INFO:rp2:Output file: {(self._report_dir / Path(report)).resolve()}", logs.output)

    # The tax report, the last one, can't be created: the three reports already written are discarded, and the reports of the earlier run
    # stay as they were. Before R10 the first three reports of the earlier run were replaced, and its tax report was kept: a mix of two runs.
    def test_creation_failure(self) -> None:
        self.assertEqual(self._run(self._first_input, _REACHES_THE_SWITCH), 0)
        earlier_reports: Dict[str, bytes] = self._snapshot()
        with patch.object(TaxReportGenerator, "generate", side_effect=RP2RuntimeError("Synthetic creation failure")):
            with self.assertLogs(LOGGER, level="INFO") as logs:
                self.assertEqual(self._run(self._second_input, _REACHES_THE_SWITCH), 1)
        self.assertEqual(self._snapshot(), earlier_reports)
        self.assertIn(f"ERROR:rp2:No report was written: the output directory {self._report_dir.resolve()} is as it was before this run", logs.output)

    # The tax report, the last one, can't be saved: like a creation failure. Before R10 every report of the earlier run was deleted before
    # its replacement was created, so the tax report of the earlier run was lost too.
    def test_save_failure(self) -> None:
        self.assertEqual(self._run(self._first_input, _REACHES_THE_SWITCH), 0)
        earlier_reports: Dict[str, bytes] = self._snapshot()
        with patch.object(_PACKAGED_DOCUMENT, "save", autospec=True, side_effect=_save_all_but_the_tax_report):
            self.assertEqual(self._run(self._second_input, _REACHES_THE_SWITCH), 1)
        self.assertEqual(self._snapshot(), earlier_reports)

    # All the reports are written, but the tax report of the earlier run can't be replaced: the moves already made (the earlier opening
    # allocation report renamed, the new reports moved into place and the earlier ones out of it) are undone, and the reports of the
    # earlier run stay as they were.
    def test_move_failure(self) -> None:
        self.assertEqual(self._run(self._first_input, _REACHES_THE_SWITCH), 0)
        earlier_reports: Dict[str, bytes] = self._snapshot()
        with patch.object(os, "replace", side_effect=self._replace_all_but_the_earlier_tax_report):
            self.assertEqual(self._run(self._second_input, _REACHES_THE_SWITCH), 1)
        self.assertEqual(self._snapshot(), earlier_reports)

    # The new tax report can't be moved into place, and the earlier one can't be moved back either: no file is lost. The other moves are
    # undone, and the earlier tax report stays in the staging directory, which isn't removed: the log says where it is.
    def test_failed_undo(self) -> None:
        self.assertEqual(self._run(self._first_input, _REACHES_THE_SWITCH), 0)
        earlier_reports: Dict[str, bytes] = self._snapshot()
        with patch.object(os, "replace", side_effect=self._replace_all_but_to_the_tax_report):
            with self.assertLogs(LOGGER, level="INFO") as logs:
                self.assertEqual(self._run(self._second_input, _REACHES_THE_SWITCH), 1)
        staging_dirs: List[Path] = list(self._report_dir.glob(".rp2_new_reports_*"))
        self.assertEqual(len(staging_dirs), 1)
        reports: Dict[str, bytes] = self._snapshot()
        self.assertEqual(reports, {**{name: data for name, data in earlier_reports.items() if name != _TAX_REPORT}, staging_dirs[0].name: b""})
        unrestored_reports: List[Path] = list(staging_dirs[0].glob(f".replaced_*/{_TAX_REPORT}"))
        self.assertEqual(len(unrestored_reports), 1)
        self.assertEqual(unrestored_reports[0].read_bytes(), earlier_reports[_TAX_REPORT])
        tax_report_path: Path = (self._report_dir / Path(_TAX_REPORT)).resolve()
        want_error: str = f"ERROR:rp2:Couldn't move {unrestored_reports[0].resolve()} back to {tax_report_path}: [Errno 13] Permission denied (synthetic)"
        self.assertIn(want_error, logs.output)
        self.assertIn(f"ERROR:rp2:The files that couldn't be moved back are in {staging_dirs[0].resolve()}", logs.output)

    # The run ends abruptly while it moves its reports (e.g. it's killed), right after it moves the full report of the earlier run out of the
    # output directory: nothing is undone. It had renamed the earlier opening allocation report and replaced the earlier Open Positions report
    # (here with prices entered by hand), so the output directory mixes the reports of both runs, and the earlier Open Positions and full
    # reports are only in the .replaced_ directory of the staging directory, which stays: deleting it would lose them (R10 of the third
    # review of eprbell/rp2#155: the docs said that it could be deleted). Running RP2 again writes the reports of one run and leaves the
    # staging directory as it is, so the reports in it can still be moved out, as the docs say.
    def test_run_ended_abruptly_while_moving_its_reports(self) -> None:
        self.assertEqual(self._run(self._first_input, _REACHES_THE_SWITCH), 0)
        (self._report_dir / Path(_OPEN_POSITIONS_REPORT)).write_bytes(b"Open Positions report of the earlier run, with prices entered by hand")
        os.utime(self._report_dir / Path(_ALLOCATION_REPORT), (_EARLIER_RUN_TIME, _EARLIER_RUN_TIME))
        earlier_reports: Dict[str, bytes] = self._snapshot()
        result: CompletedProcess[str] = self._run_and_end_abruptly(self._second_input, _REACHES_THE_SWITCH, f"replaced:{_FULL_REPORT}")
        self.assertEqual(result.returncode, 9, result.stderr)
        staging_dirs: List[Path] = list(self._report_dir.glob(".rp2_new_reports_*"))
        self.assertEqual(len(staging_dirs), 1)
        reports: Dict[str, bytes] = self._snapshot()
        self.assertEqual(sorted(reports), sorted([_ALLOCATION_REPORT, _KEPT_ALLOCATION_REPORT, _OPEN_POSITIONS_REPORT, _TAX_REPORT, staging_dirs[0].name]))
        self.assertEqual(reports[_KEPT_ALLOCATION_REPORT], earlier_reports[_ALLOCATION_REPORT])
        self.assertNotEqual(reports[_OPEN_POSITIONS_REPORT], earlier_reports[_OPEN_POSITIONS_REPORT])
        self.assertEqual(reports[_TAX_REPORT], earlier_reports[_TAX_REPORT])
        replaced_dirs: List[Path] = list(staging_dirs[0].glob(".replaced_*"))
        self.assertEqual(len(replaced_dirs), 1)
        self.assertEqual(sorted(path.name for path in staging_dirs[0].iterdir()), sorted([_FULL_REPORT, _TAX_REPORT, replaced_dirs[0].name]))
        replaced_reports: Dict[str, bytes] = {path.name: path.read_bytes() for path in replaced_dirs[0].iterdir()}
        self.assertEqual(replaced_reports, {name: earlier_reports[name] for name in (_FULL_REPORT, _OPEN_POSITIONS_REPORT)})
        # Running RP2 again: the reports of the new run are all in place (and it keeps the opening allocation report of the interrupted run,
        # renamed), and the staging directory of the interrupted run is as it was.
        self.assertEqual(self._run(self._second_input, _REACHES_THE_SWITCH), 0)
        reports = self._snapshot()
        self.assertTrue(set(_REPORTS) <= set(reports))
        self.assertEqual(len(list(self._report_dir.glob(f"{_PREFIX}fifo_opening_allocation_*.ods"))), 2)
        self.assertEqual({path.name: path.read_bytes() for path in replaced_dirs[0].iterdir()}, replaced_reports)

    # The run ends abruptly before it moves any report, here when it starts to save the tax report, the last one: the output directory is as
    # it was, and the staging directory, which stays, has no .replaced_ directory: it contains only reports of the interrupted run, so it can
    # be deleted, as the docs say.
    def test_run_ended_abruptly_while_writing_its_reports(self) -> None:
        self.assertEqual(self._run(self._first_input, _REACHES_THE_SWITCH), 0)
        earlier_reports: Dict[str, bytes] = self._snapshot()
        result: CompletedProcess[str] = self._run_and_end_abruptly(self._second_input, _REACHES_THE_SWITCH, f"save:{_TAX_REPORT}")
        self.assertEqual(result.returncode, 9, result.stderr)
        staging_dirs: List[Path] = list(self._report_dir.glob(".rp2_new_reports_*"))
        self.assertEqual(len(staging_dirs), 1)
        self.assertEqual(self._snapshot(), {**earlier_reports, staging_dirs[0].name: b""})
        self.assertEqual(sorted(path.name for path in staging_dirs[0].iterdir()), sorted(report for report in _REPORTS if report != _TAX_REPORT))

    # A run replaces the Open Positions report of the earlier run with a new one, whose Input sheet has no prices: the prices typed in the
    # earlier report are lost, as in RP2 1.7.2, and the docs warn about it. A copy of the report saved with another name keeps them: RP2 leaves
    # it as it is. Example: the price 105.5 typed for B1 is gone from the report after the next run, and still in the copy.
    def test_run_replaces_the_typed_prices(self) -> None:
        self.assertEqual(self._run(self._first_input, _REACHES_THE_SWITCH), 0)
        report_path: Path = self._report_dir / Path(_OPEN_POSITIONS_REPORT)
        self.assertEqual(_get_price(report_path, "B1"), "Enter asset value")
        _type_price(report_path, "B1", 105.5)
        self.assertEqual(_get_price(report_path, "B1"), "105.5")
        copy_path: Path = self._report_dir / Path("open_positions_with_my_prices.ods")
        shutil.copyfile(report_path, copy_path)
        self.assertEqual(self._run(self._first_input, _REACHES_THE_SWITCH), 0)
        self.assertEqual(_get_price(report_path, "B1"), "Enter asset value")
        self.assertEqual(_get_price(copy_path, "B1"), "105.5")

    # A run that doesn't reach the switch has no opening allocation: the report of the earlier run is kept, renamed with the time it was
    # written, so that it isn't mixed with the reports of this run. Before R10 it was deleted.
    def test_run_without_allocation(self) -> None:
        self.assertEqual(self._run(self._first_input, _REACHES_THE_SWITCH), 0)
        earlier_allocation: bytes = (self._report_dir / Path(_ALLOCATION_REPORT)).read_bytes()
        os.utime(self._report_dir / Path(_ALLOCATION_REPORT), (_EARLIER_RUN_TIME, _EARLIER_RUN_TIME))
        with self.assertLogs(LOGGER, level="INFO") as logs:
            self.assertEqual(self._run(self._first_input, _ENDS_BEFORE_THE_SWITCH), 0)
        reports: Dict[str, bytes] = self._snapshot()
        want_names: List[str] = sorted([report for report in _REPORTS if report != _ALLOCATION_REPORT] + [_KEPT_ALLOCATION_REPORT])
        self.assertEqual(list(reports), want_names)
        self.assertEqual(reports[_KEPT_ALLOCATION_REPORT], earlier_allocation)
        kept_path: Path = (self._report_dir / Path(_KEPT_ALLOCATION_REPORT)).resolve()
        self.assertIn(f"INFO:rp2:Kept {_ALLOCATION_REPORT}, written by an earlier run, as {kept_path}", logs.output)

    # A run replaces only the reports of the generators that it runs: after a run of all the reports, a run with generators = open_positions
    # replaces only the Open Positions report, and the other reports of the earlier run, the opening allocation report included, stay as
    # they were, with their names (R10 of the third review of eprbell/rp2#155: the docs said that a run renames the opening allocation report
    # of an earlier run whether it writes this report or not, and that the output directory doesn't mix the reports of two runs).
    def test_run_of_some_generators(self) -> None:
        self.assertEqual(self._run(self._first_input, _REACHES_THE_SWITCH), 0)
        earlier_reports: Dict[str, bytes] = self._snapshot()
        open_positions_input: Tuple[Path, Path] = write_rp2_input(
            self._report_dir.parent / Path("open_positions_input"),
            [_B1_PURCHASE, _B1_SECOND_PURCHASE],
            [],
            [],
            general_fields="generators = open_positions\n",
        )
        with self.assertLogs(LOGGER, level="INFO") as logs:
            self.assertEqual(self._run(open_positions_input, _REACHES_THE_SWITCH), 0)
        reports: Dict[str, bytes] = self._snapshot()
        self.assertEqual(list(reports), _REPORTS)
        self.assertNotEqual(reports.pop(_OPEN_POSITIONS_REPORT), earlier_reports.pop(_OPEN_POSITIONS_REPORT))
        self.assertEqual(reports, earlier_reports)
        output_files: List[str] = [line for line in logs.output if "Output file:" in line or "Kept " in line]
        self.assertEqual(output_files, [f"INFO:rp2:Output file: {(self._report_dir / Path(_OPEN_POSITIONS_REPORT)).resolve()}"])

    # A run with an opening allocation doesn't overwrite the report of the earlier run: it's kept, renamed with the time it was written. If a
    # kept report with that name exists (here the third run renames a report written in the same second as the first), a counter is added.
    # Before R10 the report of the earlier run was overwritten.
    def test_run_with_allocation(self) -> None:
        self.assertEqual(self._run(self._first_input, _REACHES_THE_SWITCH), 0)
        first_allocation: bytes = (self._report_dir / Path(_ALLOCATION_REPORT)).read_bytes()
        os.utime(self._report_dir / Path(_ALLOCATION_REPORT), (_EARLIER_RUN_TIME, _EARLIER_RUN_TIME))
        self.assertEqual(self._run(self._second_input, _REACHES_THE_SWITCH), 0)
        second_allocation: bytes = (self._report_dir / Path(_ALLOCATION_REPORT)).read_bytes()
        self.assertNotEqual(second_allocation, first_allocation)
        os.utime(self._report_dir / Path(_ALLOCATION_REPORT), (_EARLIER_RUN_TIME, _EARLIER_RUN_TIME))
        self.assertEqual(self._run(self._second_input, _REACHES_THE_SWITCH), 0)
        reports: Dict[str, bytes] = self._snapshot()
        second_kept_report: str = f"{_PREFIX}fifo_opening_allocation_2026-12-08_010203_1.ods"
        self.assertEqual(list(reports), sorted(_REPORTS + [_KEPT_ALLOCATION_REPORT, second_kept_report]))
        self.assertEqual(reports[_KEPT_ALLOCATION_REPORT], first_allocation)
        self.assertEqual(reports[second_kept_report], second_allocation)

    # -p is a prefix of the file names: with /, \ or : it's rejected before anything is written, on every system (the test runs on Windows in
    # CI too). Before R10, / and \ could put the reports outside the output directory. Before C09 of the third review, : could do it on Windows
    # (with the output directory on drive D, -p C:x_ named files in the current directory of drive C), drop the drive from the names (-p D:x_)
    # or hide the reports in streams of a file (-p report:stream_ on NTFS).
    def test_prefix_with_a_path(self) -> None:
        for prefix, forbidden_characters in (
            ("reports_2025/r10_", "'/'"),
            ("reports_2025\\r10_", "'\\'"),
            ("C:x_", "':'"),
            ("D:x_", "':'"),
            ("report:stream_", "':'"),
            ("C:\\reports\\x_", "'\\' and ':'"),
        ):
            with self.subTest(prefix=prefix):
                error: StringIO = StringIO()
                with redirect_stderr(error):
                    self.assertEqual(self._run(self._first_input, [], prefix=prefix), 2)
                self.assertIn(
                    f"argument -p/--prefix: '{prefix}' contains {forbidden_characters}: the prefix is prepended to the file names of the reports, "
                    "and can't contain /, \\ or :, which would name a directory, a drive or a stream of a file: use -o for the output directory",
                    error.getvalue(),
                )
                self.assertFalse(self._report_dir.exists())


# Runs that use the same output directory move their reports into it one at a time (see StagedOutput.publish()). Otherwise two runs could
# choose the same name for the opening allocation report of an earlier run, and the second would overwrite it. The schedule: run B chooses
# the name and pauses before moving any file, then run A starts to move its reports, then run B goes on. Run A must wait for run B, and
# then keep the report of run B with another name: in the end the output directory has all three opening allocation reports, ORIGINAL (of
# the earlier run), RUN B and RUN A. Before the fix run A didn't wait: it gave ORIGINAL the name chosen by run B, and run B then moved the
# report of run A to that name, so ORIGINAL was lost.
class TestRunsAtTheSameTime(unittest.TestCase):
    def setUp(self) -> None:
        self._output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path(self._testMethodName)
        shutil.rmtree(self._output_dir, ignore_errors=True)
        self._output_dir.mkdir(parents=True)
        original: Path = self._output_dir / Path(_ALLOCATION_REPORT)
        original.write_bytes(b"ORIGINAL")
        os.utime(original, (_EARLIER_RUN_TIME, _EARLIER_RUN_TIME))
        self._name_chosen: threading.Event = threading.Event()
        self._resume: threading.Event = threading.Event()
        self._errors: Dict[str, BaseException] = {}

    # A run that has written its opening allocation report, with the given contents, in its staging directory.
    def _stage(self, contents: bytes) -> StagedOutput:
        staged_output: StagedOutput = StagedOutput(self._output_dir)
        (staged_output.staging_dir / Path(_ALLOCATION_REPORT)).write_bytes(contents)
        return staged_output

    # The reports in the output directory and their contents.
    def _reports(self) -> Dict[str, bytes]:
        return {path.name: path.read_bytes() for path in sorted(self._output_dir.glob("*.ods"))}

    # Chooses the name of a kept report like StagedOutput, then, in the thread named "run B", pauses until the test resumes it.
    def _choose_name_and_pause(self, path: Path) -> Path:
        result: Path = _get_kept_file_path(path)
        if threading.current_thread().name == "run B":
            self._name_chosen.set()
            self._resume.wait(timeout=60)
        return result

    # Starts a thread with the given name that publishes the reports of staged_output. If publishing fails, the error is recorded with the
    # name of the thread, and the reports are discarded, as RP2 does.
    def _start_publishing(self, staged_output: StagedOutput, name: str) -> threading.Thread:
        def publish() -> None:
            try:
                staged_output.publish([_ALLOCATION_REPORT])
            except BaseException as exc:  # pylint: disable=broad-exception-caught
                self._errors[name] = exc
                staged_output.discard()

        thread: threading.Thread = threading.Thread(target=publish, name=name, daemon=True)
        thread.start()
        return thread

    # Makes os.open() fail in run A as if another user had created the lock file: run A can't write it (mode 0644) or, if is_readable is
    # False, can't open it at all (mode 0600). The error is synthetic because the tests can run as root, who can open any file.
    @staticmethod
    def _patch_open(is_readable: bool) -> Any:
        original_open: Any = os.open

        def open_file(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
            if Path(path).name == _LOCK_FILE and threading.current_thread().name == "run A" and (flags & os.O_RDWR or not is_readable):
                raise PermissionError(errno.EACCES, "Permission denied (synthetic)", str(path))
            result: int = original_open(path, flags, *args, **kwargs)
            return result

        return patch.object(os, "open", open_file)

    def test_runs_move_their_reports_one_at_a_time(self) -> None:
        self._check_that_run_a_waits_for_run_b()

    # The same when the runs belong to different users, e.g. to root, in a container, and to Bob: run B, the first one, creates the lock file,
    # and run A can only read it, which is enough to lock it. Before, run A stopped with a PermissionError and wrote no report.
    def test_runs_of_different_users_move_their_reports_one_at_a_time(self) -> None:
        with self._patch_open(is_readable=True):
            self._check_that_run_a_waits_for_run_b()

    def _check_that_run_a_waits_for_run_b(self) -> None:
        run_a: StagedOutput = self._stage(b"RUN A")
        run_b: StagedOutput = self._stage(b"RUN B")
        with patch("rp2.staged_output._get_kept_file_path", self._choose_name_and_pause):
            run_b_thread: threading.Thread = self._start_publishing(run_b, "run B")
            self.assertTrue(self._name_chosen.wait(timeout=60))
            run_a_thread: threading.Thread = self._start_publishing(run_a, "run A")
            # While run B is paused, run A waits: after a second it hasn't moved any file.
            run_a_thread.join(timeout=1)
            run_a_waited: bool = run_a_thread.is_alive()
            reports_while_run_b_is_paused: Dict[str, bytes] = self._reports()
            self._resume.set()
            run_b_thread.join(timeout=60)
            run_a_thread.join(timeout=60)
        no_errors: Dict[str, BaseException] = {}
        self.assertEqual(self._errors, no_errors)
        reports: Dict[str, bytes] = self._reports()
        self.assertEqual(reports.pop(_KEPT_ALLOCATION_REPORT), b"ORIGINAL")
        self.assertEqual(reports.pop(_ALLOCATION_REPORT), b"RUN A")
        # The report of run B, kept with the time it was written.
        want_run_b: List[bytes] = [b"RUN B"]
        self.assertEqual(list(reports.values()), want_run_b)
        self.assertTrue(run_a_waited)
        self.assertEqual(reports_while_run_b_is_paused, {_ALLOCATION_REPORT: b"ORIGINAL"})

    # A run waits for at most a minute (here half a second): if the other run is still moving its reports, it stops with an error without
    # moving any file, and its reports are discarded.
    def test_waiting_has_a_limit(self) -> None:
        run_a: StagedOutput = self._stage(b"RUN A")
        run_b: StagedOutput = self._stage(b"RUN B")
        with patch("rp2.staged_output._get_kept_file_path", self._choose_name_and_pause), patch("rp2.staged_output._LOCK_TIMEOUT", 0.5):
            run_b_thread: threading.Thread = self._start_publishing(run_b, "run B")
            self.assertTrue(self._name_chosen.wait(timeout=60))
            run_a_thread: threading.Thread = self._start_publishing(run_a, "run A")
            run_a_thread.join(timeout=60)
            reports_after_the_error: Dict[str, bytes] = self._reports()
            self._resume.set()
            run_b_thread.join(timeout=60)
        self.assertEqual(list(self._errors), ["run A"])
        self.assertIsInstance(self._errors["run A"], RP2RuntimeError)
        self.assertEqual(
            str(self._errors["run A"]),
            f"Another run of RP2 is still moving its reports into {self._output_dir.resolve()} after 0.5 seconds: the reports of this run "
            "weren't moved there. Run RP2 again when the other run is done",
        )
        self.assertEqual(reports_after_the_error, {_ALLOCATION_REPORT: b"ORIGINAL"})
        self.assertFalse(run_a.staging_dir.exists())
        # Run B then moved its reports as usual.
        self.assertEqual(self._reports(), {_KEPT_ALLOCATION_REPORT: b"ORIGINAL", _ALLOCATION_REPORT: b"RUN B"})

    # Publishes the reports of a run A that can't lock the lock file: it moves them without the lock, with a warning that shows the error.
    def _check_run_without_lock(self, want_error: str) -> None:
        run_a: StagedOutput = self._stage(b"RUN A")
        with self.assertLogs(LOGGER, level="WARNING") as logs:
            self._start_publishing(run_a, "run A").join(timeout=60)
        no_errors: Dict[str, BaseException] = {}
        self.assertEqual(self._errors, no_errors)
        self.assertEqual(self._reports(), {_KEPT_ALLOCATION_REPORT: b"ORIGINAL", _ALLOCATION_REPORT: b"RUN A"})
        want_warning: str = (
            f"WARNING:rp2:Couldn't lock {(self._output_dir / Path(_LOCK_FILE)).resolve()} ({want_error}): the reports are moved without it, so another "
            "run that moves its reports into the same directory at the same time could overwrite a kept report"
        )
        self.assertEqual(logs.output, [want_warning])

    # The file system of the output directory doesn't support locks (e.g. some network drives).
    def test_file_system_without_locks(self) -> None:
        with patch("rp2.staged_output._try_lock", side_effect=OSError(errno.ENOLCK, "No locks available (synthetic)")):
            self._check_run_without_lock(f"[Errno {errno.ENOLCK}] No locks available (synthetic)")

    # The lock file belongs to another user, and this one can't even read it. Before, the run stopped with a PermissionError.
    def test_lock_file_that_cannot_be_opened(self) -> None:
        lock_path: Path = self._output_dir / Path(_LOCK_FILE)
        with self._patch_open(is_readable=False):
            self._check_run_without_lock(f"[Errno {errno.EACCES}] Permission denied (synthetic): {str(lock_path)!r}")

    # A read-only lock file, with the real error of the system (as root the file opens as usual): the run locks it, without a warning.
    def test_read_only_lock_file(self) -> None:
        lock_path: Path = self._output_dir / Path(_LOCK_FILE)
        lock_path.touch()
        lock_path.chmod(0o444)
        # On Windows a read-only file can't be deleted.
        self.addCleanup(lock_path.chmod, 0o666)
        run_a: StagedOutput = self._stage(b"RUN A")
        with self.assertNoLogs(LOGGER, level="WARNING"):
            run_a.publish([_ALLOCATION_REPORT])
        self.assertEqual(self._reports(), {_KEPT_ALLOCATION_REPORT: b"ORIGINAL", _ALLOCATION_REPORT: b"RUN A"})


# The permissions of a file or directory: on Windows the entries of its access control list, which icacls prints one per line, after the path
# (e.g. "D:\reports\x_fifo_open_positions.ods BUILTIN\Users:(I)(RX)"), and elsewhere its mode.
def _get_permissions(path: Path) -> List[str]:
    result: List[str]
    if sys.platform == "win32":
        output: str = run(["icacls", str(path)], check=True, capture_output=True, encoding="utf-8", errors="replace").stdout
        result = [line.strip() for line in output.replace(str(path), "", 1).splitlines() if ":(" in line]
    else:
        result = [oct(path.stat().st_mode)]
    return result


# The staging directory has the permissions of any directory that is made in the output directory, and the reports those of any file. Before,
# only the current user could open the staging directory: so, on Windows with a recent version of Python (e.g. 3.12.4), only the current user
# could open the reports too (see _create_directory()).
class TestPermissions(unittest.TestCase):
    def setUp(self) -> None:
        self._output_dir: Path = ROOT_PATH / Path("output") / Path(self.__module__) / Path(self._testMethodName)
        shutil.rmtree(self._output_dir, ignore_errors=True)
        self._output_dir.mkdir(parents=True)

    def test_permissions_of_the_reports(self) -> None:
        other_dir: Path = self._output_dir / Path("other_directory")
        other_dir.mkdir()
        other_file: Path = self._output_dir / Path("other_file.ods")
        other_file.write_bytes(b"OTHER FILE")
        staged_output: StagedOutput = StagedOutput(self._output_dir)
        self.assertEqual(_get_permissions(staged_output.staging_dir), _get_permissions(other_dir))
        (staged_output.staging_dir / Path(_TAX_REPORT)).write_bytes(b"REPORT")
        staged_output.publish([])
        permissions: List[str] = _get_permissions(self._output_dir / Path(_TAX_REPORT))
        self.assertGreater(len(permissions), 0)
        self.assertEqual(permissions, _get_permissions(other_file))

    # A directory of another run has the random name: the run takes another name.
    def test_name_of_another_directory(self) -> None:
        (self._output_dir / Path(".rp2_new_reports_00000000")).mkdir()
        with patch("rp2.staged_output.secrets.token_hex", side_effect=["00000000", "00000001"]):
            staged_output: StagedOutput = StagedOutput(self._output_dir)
        self.assertEqual(staged_output.staging_dir, self._output_dir / Path(".rp2_new_reports_00000001"))
        self.assertTrue(staged_output.staging_dir.is_dir())


# C09 of the third review of eprbell/rp2#155: the path of each report is checked where it's built, so that a report is always directly in the
# output directory, with the name it's given, on any system (see get_output_file_path()). The examples use the path rules of Windows
# (PureWindowsPath), which apply on every system, and those of the other systems (PurePosixPath).
class TestOutputFilePath(unittest.TestCase):
    def test_output_file_path(self) -> None:
        windows_dir = PureWindowsPath("D:/output/.rp2_new_reports_x")
        posix_dir = PurePosixPath("/home/bob/output/.rp2_new_reports_x")
        for output_dir in (windows_dir, posix_dir):
            with self.subTest(output_dir=str(output_dir)):
                self.assertEqual(get_output_file_path(output_dir, "x_fifo_open_positions.ods"), output_dir / "x_fifo_open_positions.ods")
        # With Windows paths, a name on another drive is a path in the current directory of that drive (C:), and a name on the same drive (D:)
        # loses the drive. With POSIX paths, a name with / is in a directory.
        for output_dir, file_name, path in (
            (windows_dir, "C:x_fifo_open_positions.ods", "C:x_fifo_open_positions.ods"),
            (windows_dir, "D:x_fifo_open_positions.ods", "D:\\output\\.rp2_new_reports_x\\x_fifo_open_positions.ods"),
            (posix_dir, "reports/x_fifo_open_positions.ods", "/home/bob/output/.rp2_new_reports_x/reports/x_fifo_open_positions.ods"),
        ):
            error = f"The output file name '{file_name}' isn't a file name in the output directory {output_dir}: it would be {path}"
            with self.subTest(file_name=file_name), self.assertRaisesRegex(RP2ValueError, f"^{re.escape(error)}$"):
                get_output_file_path(output_dir, file_name)

    # The report generators check the prefix too, for the Python API: e.g. the opening allocation report, also when RP2 computes the names
    # of the files to keep (see AbstractReportGenerator.get_kept_output_file_paths()).
    def test_prefix_of_the_report_generators(self) -> None:
        with self.assertRaisesRegex(RP2ValueError, "^'C:x_' contains ':': the prefix is prepended to the file names of the reports"):
            OpeningAllocationGenerator().get_kept_output_file_paths({1970: "fifo"}, "output", "C:x_")
        self.assertEqual(
            OpeningAllocationGenerator().get_kept_output_file_paths({1970: "fifo"}, "output", "x_"), [Path("output/x_fifo_opening_allocation.ods")]
        )


if __name__ == "__main__":
    unittest.main()
