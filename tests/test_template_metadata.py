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

# REPORTS-7 of the third review of eprbell/rp2#155: the opening allocation template, which per-wallet application added as a copy of the
# Open Positions template, had the authoring metadata of that template (the printer of its author, "Photosmart 7520 series", its editing
# time and cycles, and its thumbnail, a preview of the Open Positions template) and the generator string of the Python build that saved it.
# Each opening allocation report copied the printer settings and the thumbnail. Now the template has no authoring metadata (see
# template_metadata.py). The other templates still have the metadata of their authors: the review left them for after PR155.

import re
import shutil
import unittest
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Set
from xml.etree import ElementTree

from input_file_common import ROOT_PATH, US_COUNTRY_SECTION, InputRow, RP2Run, run_rp2
from spreadsheet_values import LIBREOFFICE_SKIP_REASON, recalculate
from template_metadata import get_authoring_metadata, remove_authoring_metadata

_TEMPLATE_DIR: Path = ROOT_PATH / Path("src") / Path("rp2") / Path("plugin") / Path("report") / Path("data")
_OPENING_ALLOCATION_TEMPLATE: Path = _TEMPLATE_DIR / Path("us") / Path("template_opening_allocation_en.ods")
_OUTPUT_DIR: Path = ROOT_PATH / Path("output") / Path(__name__)

# Bob buys 2 B1 on Coinbase in 2024 and moves 1 to Kraken, so both wallets get unused lots at the switch to per-wallet application
# (January 1, 2025), with the allocation rule of the configuration, and sells 0.5 on Kraken in 2025.
_COUNTRY_SECTION: str = US_COUNTRY_SECTION + "unused_basis_allocation_method = fifo\nunused_basis_allocation_wallet_order = Kraken/Bob, Coinbase/Bob\n"
_IN_ROWS: List[InputRow] = [["2024-01-10T12:00Z", "Coinbase", "Bob", "", "", "Buy", "B1", 2.0, 100.0, "", "", "", "i1", ""]]
_OUT_ROWS: List[InputRow] = [["2025-03-10T12:00Z", "Kraken", "Bob", "", "", "Sell", "B1", 0.5, 200.0, 0.0, "", "", "o1", ""]]
_INTRA_ROWS: List[InputRow] = [["2024-02-10T12:00Z", "Coinbase", "Bob", "Kraken", "Bob", "", "B1", 1.0, 150.0, "", 1.0, "", "t1", ""]]

_CONFIG_NAMESPACE: str = "urn:oasis:names:tc:opendocument:xmlns:config:1.0"

# An error that LibreOffice shows in a cell, e.g. Err:502 or #VALUE!.
_SPREADSHEET_ERROR: re.Pattern[str] = re.compile(r"Err:\d+|#(?:VALUE!|REF!|NAME\?|N/A|DIV/0!|NUM!|NULL!)")


# The names of the settings of an ODS file (settings.xml), e.g. PrinterName or ShowGrid.
def _get_setting_names(ods_file: zipfile.ZipFile) -> Set[str]:
    settings: ElementTree.Element = ElementTree.fromstring(ods_file.read("settings.xml"))
    result: Set[str] = set()
    for element in settings.iter():
        name: Optional[str] = element.get(f"{{{_CONFIG_NAMESPACE}}}name")
        if name is not None:
            result.add(name)
    return result


class TestTemplateMetadata(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        shutil.rmtree(_OUTPUT_DIR, ignore_errors=True)
        _OUTPUT_DIR.mkdir(parents=True)

    def test_opening_allocation_template(self) -> None:
        no_metadata: List[str] = []
        self.assertEqual(get_authoring_metadata(_OPENING_ALLOCATION_TEMPLATE), no_metadata)

    # remove_authoring_metadata() removes the metadata of a copy of the Open Positions template, which has it, and changes nothing else: the
    # files that hold the sheets, formulas and styles (content.xml, styles.xml) and the others are the same, settings.xml loses only the
    # printer settings, the manifest no longer lists the thumbnail, and the mimetype is the first file, uncompressed, as ODF requires.
    def test_remove_authoring_metadata(self) -> None:
        original_path: Path = _TEMPLATE_DIR / Path("us") / Path("template_open_positions_en.ods")
        cleaned_path: Path = _OUTPUT_DIR / Path("template_open_positions_en.ods")
        shutil.copyfile(original_path, cleaned_path)
        self.assertIn("settings.xml: PrinterName Photosmart 7520 series", get_authoring_metadata(cleaned_path))
        remove_authoring_metadata(cleaned_path)
        no_metadata: List[str] = []
        self.assertEqual(get_authoring_metadata(cleaned_path), no_metadata)
        with zipfile.ZipFile(original_path) as original_file, zipfile.ZipFile(cleaned_path) as cleaned_file:
            first: zipfile.ZipInfo = cleaned_file.infolist()[0]
            self.assertEqual((first.filename, first.compress_type), ("mimetype", zipfile.ZIP_STORED))
            want_names: List[str] = [name for name in original_file.namelist() if name != "Thumbnails/thumbnail.png"]
            self.assertCountEqual(cleaned_file.namelist(), want_names)
            for name in want_names:
                if name not in ("meta.xml", "settings.xml", "META-INF/manifest.xml"):
                    with self.subTest(name=name):
                        self.assertEqual(cleaned_file.read(name), original_file.read(name))
            printer_settings: Set[str] = {"PrinterName", "PrinterSetup", "PrinterPaperFromSetup"}
            self.assertEqual(_get_setting_names(cleaned_file), _get_setting_names(original_file) - printer_settings)
            self.assertNotIn("Thumbnails/thumbnail.png", cleaned_file.read("META-INF/manifest.xml").decode("utf-8"))

    # An opening allocation report has no printer settings and no thumbnail, which it would copy from its template. ezodf writes meta.xml when
    # it saves the report (the date, its generator and an editing count), for every report: the review left that for after PR155.
    def test_opening_allocation_report(self) -> None:
        report_path: Path = self._write_opening_allocation_report()
        copied_metadata: List[str] = [item for item in get_authoring_metadata(report_path) if not item.startswith("meta.xml:")]
        no_metadata: List[str] = []
        self.assertEqual(copied_metadata, no_metadata)

    # LibreOffice opens an opening allocation report made with the template: it has all its sheets, and no cell shows an error.
    def test_opening_allocation_report_in_libreoffice(self) -> None:
        if LIBREOFFICE_SKIP_REASON is not None:
            self.skipTest(LIBREOFFICE_SKIP_REASON)
        sheets: Dict[str, List[List[str]]] = recalculate(self._write_opening_allocation_report(), _OUTPUT_DIR / Path("libreoffice"))
        want_sheets: List[str] = ["Legend", "Summary", "Wallets", "Unused Lots", "Allocation"]
        self.assertCountEqual(sheets, want_sheets)
        errors: List[str] = [f"{sheet}: {value}" for sheet, rows in sheets.items() for row in rows for value in row if _SPREADSHEET_ERROR.fullmatch(value)]
        no_errors: List[str] = []
        self.assertEqual(errors, no_errors)
        # The Allocation sheet has the allocation of both wallets.
        allocation: str = str(sheets["Allocation"])
        self.assertIn("Coinbase", allocation)
        self.assertIn("Kraken", allocation)

    # Runs RP2 (US, with per-wallet application from 2025) with only the opening allocation report and returns its path.
    def _write_opening_allocation_report(self) -> Path:
        result: RP2Run = run_rp2(
            _OUTPUT_DIR / Path(self._testMethodName),
            _IN_ROWS,
            _OUT_ROWS,
            _INTRA_ROWS,
            country_section=_COUNTRY_SECTION,
            general_fields="generators = opening_allocation\n",
        )
        self.assertEqual(result.returncode, 0, msg=result.output)
        return result.get_report_path("opening_allocation")


if __name__ == "__main__":
    unittest.main()
