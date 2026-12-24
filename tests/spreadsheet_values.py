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

# The values that a spreadsheet program computes from the formulas of a report: the golden files compare formulas only as text, so they
# don't show what a formula computes (e.g. that the totals of a holder are numbers when the assets of another holder have no price yet).
# LibreOffice (in headless mode, without a window) opens the report, recalculates every formula and saves the values of each sheet as CSV.
# It uses a user profile of its own, set to recalculate the formulas when it loads a file: otherwise it can show the values stored in the
# file. The tests that use it are skipped where LibreOffice isn't installed, unless the environment variable RP2_REQUIRE_LIBREOFFICE is set:
# then they fail. The Ubuntu jobs of CI install LibreOffice and set it.

import csv
import os
import shutil
from pathlib import Path
from subprocess import CompletedProcess, run
from typing import Dict, List, Optional

# The LibreOffice program, if installed.
SOFFICE: Optional[str] = shutil.which("soffice") or shutil.which("libreoffice")
# Why the tests that need LibreOffice are skipped, or None if they run.
LIBREOFFICE_SKIP_REASON: Optional[str] = (
    None if SOFFICE or os.environ.get("RP2_REQUIRE_LIBREOFFICE") else "LibreOffice isn't installed (set RP2_REQUIRE_LIBREOFFICE to fail instead)"
)

# The setting of the user profile: recalculate every formula when a file is loaded (ODFRecalcMode 0 means "always").
_PROFILE_SETTINGS: str = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="ODFRecalcMode" oor:op="fuse"><value>0</value></prop></item>
</oor:items>
"""
# The CSV export of LibreOffice: comma, double quote, UTF-8, the values as they are (not as shown), no formulas, every sheet in its own file
# (named after the file and the sheet: e.g. report-Asset.csv).
_CSV_FILTER: str = "csv:Text - txt - csv (StarCalc):44,34,76,1,,0,false,true,false,false,false,-1"


# The values of every sheet of the spreadsheet at path, recalculated by LibreOffice: by sheet name, the rows of text of the sheet, as in its
# CSV export. A number is written as LibreOffice exports it (e.g. 2150 or 19.4444444444444%), an error as LibreOffice shows it (e.g.
# #VALUE! or Err:522). work_dir holds the user profile and the CSV files.
def recalculate(path: Path, work_dir: Path) -> Dict[str, List[List[str]]]:
    if SOFFICE is None:
        raise RuntimeError("LibreOffice (soffice) isn't installed")
    profile_dir: Path = work_dir / Path("libreoffice_profile")
    settings_path: Path = profile_dir / Path("user") / Path("registrymodifications.xcu")
    if not settings_path.exists():
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        settings_path.write_text(_PROFILE_SETTINGS, encoding="utf-8")
    csv_dir: Path = work_dir / Path(f"csv_{path.stem}")
    shutil.rmtree(csv_dir, ignore_errors=True)
    csv_dir.mkdir(parents=True)
    result: CompletedProcess[str] = run(
        [SOFFICE, f"-env:UserInstallation={profile_dir.resolve().as_uri()}", "--headless", "--convert-to", _CSV_FILTER, "--outdir", str(csv_dir), str(path)],
        check=False,
        capture_output=True,
        text=True,
        timeout=300,
    )
    sheets: Dict[str, List[List[str]]] = {}
    for csv_path in sorted(csv_dir.glob(f"{path.stem}-*.csv")):
        with open(csv_path, encoding="utf-8", newline="") as csv_file:
            sheets[csv_path.stem[len(path.stem) + 1 :]] = list(csv.reader(csv_file))
    if not sheets:
        raise RuntimeError(f"LibreOffice didn't convert {path} (exit code {result.returncode}): {result.stdout} {result.stderr}")
    return sheets


# The number in a value of recalculate() (e.g. 2150, or 0.194444444444444 for 19.4444444444444%), or None if it's not a number (e.g. an
# error).
def get_number(value: str) -> Optional[float]:
    try:
        return float(value[:-1]) / 100 if value.endswith("%") else float(value)
    except ValueError:
        return None
