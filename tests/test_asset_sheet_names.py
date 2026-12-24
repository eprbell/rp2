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

# REP-3 of the third review of eprbell/rp2#155: sheet names can't have quotes (ezodf replaces them with spaces), so the assets B 1 and B'1
# both had the sheets B 1 In-Out and B 1 Tax in the full report, and B 1_2024 in the Japanese tax report, and the links and formulas that
# named these sheets reached only one of them. Now each asset has a label of its own in the names of its sheets (see
# get_asset_sheet_labels()): B 1 keeps B 1 and B'1 is B 1 (2).

import os
import re
import shutil
import unittest
from pathlib import Path
from subprocess import run
from typing import Dict, Iterator, List, Optional, Set, Tuple

from input_file_common import GENERAL_SECTION, HEADER_SECTIONS, IN_HEADER, OUT_HEADER, InputRow
from ods_diff import ODSSheet, RowHyperlink, get_quoted_sheet_references, parse_row_hyperlink, read_sheets, write_ods_input
from spreadsheet_values import LIBREOFFICE_SKIP_REASON, get_number, recalculate

from rp2.plugin.report.abstract_ods_generator import check_unique_sheet_names, get_asset_sheet_labels
from rp2.rp2_error import RP2RuntimeError

ROOT_PATH: Path = Path(os.path.dirname(__file__)).parent.absolute()

# Each asset is bought on 2024-01-10 (amount and price) and partly sold on 2024-06-10 (amount, at twice the price), on Coinbase for Bob. The
# amounts differ, so each asset ends 2024 with a balance of its own: B1 0.5, B'1 1.5 and B 1 3.
_ASSET_2_TRADES: Dict[str, Tuple[float, float, float]] = {"B1": (1.0, 0.5, 10.0), "B'1": (2.0, 0.5, 100.0), "B 1": (4.0, 1.0, 1000.0)}
_ASSET_2_BALANCE: Dict[str, float] = {asset: bought - sold for asset, (bought, sold, _) in _ASSET_2_TRADES.items()}
_ASSETS: Set[str] = set(_ASSET_2_TRADES)
# No wrong link or reference.
_NONE: List[str] = []

# The sheets of the reports: B 1 comes before B'1 in sorted order, so it keeps its sheet name and B'1 is B 1 (2).
_FULL_REPORT_SHEETS: List[str] = ["Legend", "Summary", "B 1 In-Out", "B 1 Tax", "B 1 (2) In-Out", "B 1 (2) Tax", "B1 In-Out", "B1 Tax"]
_REPORT_2_SHEETS: Dict[str, List[str]] = {
    "us_fifo_rp2_full_report.ods": _FULL_REPORT_SHEETS,
    "jp_fifo_rp2_full_report.ods": _FULL_REPORT_SHEETS,
    "jp_fifo_tax_report_jp.ods": ["Legend", "2024_Summary", "B 1_2024", "B 1 (2)_2024", "B1_2024"],
}


# The row of a cell: e.g. 23 for K23.
def _get_row(address: str) -> int:
    match: Optional[re.Match[str]] = re.fullmatch(r"[A-Z]+(\d+)", address)
    if match is None:
        raise ValueError(f"Not the address of a cell: {address}")
    return int(match.group(1))


# The first sheet with the given name: the one that LibreOffice shows for a link or a formula that names it.
def _get_sheet(sheets: List[ODSSheet], name: str) -> ODSSheet:
    for sheet in sheets:
        if sheet.name == name:
            return sheet
    raise ValueError(f"No sheet named {name}")


# The text of a cell of a sheet (empty if the cell has none), or the text that it shows if it's a link to a row.
def _get_text(sheet: ODSSheet, address: str) -> str:
    for cell in sheet.cells:
        if cell.address == address:
            link: Optional[RowHyperlink] = parse_row_hyperlink(cell.formula) if cell.formula is not None else None
            return link.text if link is not None else cell.text
    return ""


# The assets that the cells of a row show, as text or as the text of a link: e.g. {"B'1"} for a row of the Tax sheet of B'1.
def _get_row_assets(sheet: ODSSheet, row: int) -> Set[str]:
    return {text for text in (_get_text(sheet, cell.address) for cell in sheet.cells if _get_row(cell.address) == row) if text in _ASSET_2_TRADES}


class TestAssetSheetLabels(unittest.TestCase):
    # B 1, B"1 and B'1 have the same sheet name (B 1): the first in sorted order keeps it, the others get a number. Sheet names are compared
    # ignoring case, as in LibreOffice, so b1 gets a number too.
    def test_same_sheet_name(self) -> None:
        want: Dict[str, str] = {"B 1": "B 1", 'B"1': "B 1 (2)", "B'1": "B 1 (3)", "B1": "B1", "b1": "b1 (2)"}
        self.assertEqual(get_asset_sheet_labels(["B1", "b1", "B'1", "B 1", 'B"1']), want)
        # The labels don't depend on the order of the assets.
        self.assertEqual(get_asset_sheet_labels(["b1", 'B"1', "B 1", "B'1", "B1"]), want)

    # An asset keeps its sheet name if no asset before it has the same: an asset named B 1 (2) keeps it, so B'1 is B 1 (3). Likewise, a (2)
    # keeps its name, although a comes before it and gets a number too (A comes first and keeps its name).
    def test_label_that_is_the_name_of_an_asset(self) -> None:
        want: Dict[str, str] = {"B 1": "B 1", "B 1 (2)": "B 1 (2)", "B'1": "B 1 (3)"}
        self.assertEqual(get_asset_sheet_labels(["B'1", "B 1 (2)", "B 1"]), want)
        want = {"A": "A", "a": "a (3)", "a (2)": "a (2)"}
        self.assertEqual(get_asset_sheet_labels(["a (2)", "a", "A"]), want)

    # Assets whose sheet names are unique keep them, as in RP2 1.7.2: e.g. the reports of the golden files don't change.
    def test_unique_sheet_names(self) -> None:
        assets: List[str] = ["BTC", "ETH", "B.1", "ビットコイン"]
        want: Dict[str, str] = {asset: asset for asset in assets}
        self.assertEqual(get_asset_sheet_labels(assets), want)


# What check_unique_sheet_names() reads of a report (an ezodf document): the path of its file (docname) and the names of its sheets
# (sheets.names()).
class _Sheets:
    def __init__(self, names: List[str]) -> None:
        self.__names: List[str] = names

    def names(self) -> Iterator[str]:
        return iter(self.__names)


class _Report:
    def __init__(self, docname: str, sheet_names: List[str]) -> None:
        self.docname: str = docname
        self.sheets: _Sheets = _Sheets(sheet_names)


class TestCheckUniqueSheetNames(unittest.TestCase):
    # RP2 doesn't save a report with two sheets of the same name, ignoring case: it stops with an error that names them.
    def test_same_sheet_name(self) -> None:
        report: _Report = _Report("reports/x_fifo_rp2_full_report.ods", ["Summary", "B 1 Tax", "B1 Tax", "b1 tax", "B 1 Tax"])
        with self.assertRaises(RP2RuntimeError) as context:
            check_unique_sheet_names(report)
        want: str = "Internal error: the report x_fifo_rp2_full_report.ods has more than one sheet named B 1 Tax, B1 Tax, b1 tax"
        self.assertEqual(str(context.exception), want)

    def test_unique_sheet_names(self) -> None:
        check_unique_sheet_names(_Report("reports/x_fifo_rp2_full_report.ods", ["Summary", "B 1 Tax", "B 1 (2) Tax", "B1 Tax", "b1 (2) tax"]))


# The full report (US and JP) and the Japanese tax report of the three assets of _ASSET_2_TRADES.
class TestReportsOfAssetsWithTheSameSheetName(unittest.TestCase):
    output_dir: Path
    report_2_path: Dict[str, Path]

    @classmethod
    def setUpClass(cls) -> None:
        cls.output_dir = ROOT_PATH / Path("output") / Path(cls.__module__)
        shutil.rmtree(cls.output_dir, ignore_errors=True)
        cls.output_dir.mkdir(parents=True)
        asset_2_rows: Dict[str, List[InputRow]] = {}
        for asset, (bought, sold, price) in _ASSET_2_TRADES.items():
            asset_2_rows[asset] = [
                ["IN"],
                IN_HEADER,
                ["2024-01-10T12:00Z", "Coinbase", "Bob", "", "", "Buy", asset, bought, price, "", "", "", f"buy {asset}", ""],
                ["TABLE END"],
                ["OUT"],
                OUT_HEADER,
                ["2024-06-10T12:00Z", "Coinbase", "Bob", "", "", "Sell", asset, sold, 2 * price, 0.0, "", "", f"sell {asset}", ""],
                ["TABLE END"],
            ]
        input_path: Path = cls.output_dir / Path("input.ods")
        write_ods_input(input_path, asset_2_rows)
        configuration_path: Path = cls.output_dir / Path("config.ini")
        general_section: str = GENERAL_SECTION.replace("assets = B1", f"assets = {', '.join(_ASSET_2_TRADES)}")
        configuration_path.write_text(general_section + HEADER_SECTIONS, encoding="utf-8")
        for country, extra_arguments in (("us", []), ("jp", ["-g", "en"])):
            run(
                [
                    f"rp2_{country}",
                    "-m",
                    "fifo",
                    *extra_arguments,
                    "-o",
                    str(cls.output_dir / Path(country)),
                    "-p",
                    f"{country}_",
                    str(configuration_path),
                    str(input_path),
                ],
                check=True,
            )
        cls.report_2_path = {path.name: path for path in sorted(cls.output_dir.glob("*/*.ods"))}

    # Each asset has sheets of its own, and the sheet names of each report are unique.
    def test_sheet_names(self) -> None:
        for report, sheet_names in _REPORT_2_SHEETS.items():
            with self.subTest(report=report):
                names: List[str] = [sheet.name for sheet in read_sheets(self.report_2_path[report])]
                self.assertCountEqual(names, sheet_names)

    # Each link of the full report goes to a row of the asset of its own row: the Summary rows of an asset to the Tax sheet of that asset, the
    # rows of a Tax sheet to the In-Out sheet of its asset. Before, the links of B'1 went to the sheets of B 1, which came first in the report.
    def test_full_report_links(self) -> None:
        for report in ("us_fifo_rp2_full_report.ods", "jp_fifo_rp2_full_report.ods"):
            with self.subTest(report=report):
                sheets: List[ODSSheet] = read_sheets(self.report_2_path[report])
                wrong_links: List[str] = []
                linked_assets: Set[str] = set()
                for sheet in sheets:
                    for cell in sheet.cells:
                        link: Optional[RowHyperlink] = parse_row_hyperlink(cell.formula) if cell.formula is not None else None
                        if link is None:
                            continue
                        assets: Set[str] = _get_row_assets(sheet, _get_row(cell.address))
                        target_assets: Set[str] = _get_row_assets(_get_sheet(sheets, link.sheet), link.row)
                        if len(assets) != 1 or target_assets != assets:
                            wrong_links.append(f"{sheet.name}.{cell.address} ({sorted(assets)}) -> {link.sheet}.{link.row} ({sorted(target_assets)})")
                        linked_assets |= assets
                self.assertEqual(wrong_links, _NONE)
                self.assertEqual(linked_assets, _ASSETS)

    # Each row of the year summary of the Japanese tax report refers to the sheet of its own asset: the sheet whose Name of Virtual Currency
    # (cell H2) is the asset of the row (column A). Before, the row of B'1 referred to the sheet of B 1, which came first in the report.
    def test_japanese_summary_references(self) -> None:
        sheets: List[ODSSheet] = read_sheets(self.report_2_path["jp_fifo_tax_report_jp.ods"])
        summary: ODSSheet = _get_sheet(sheets, "2024_Summary")
        wrong_references: List[str] = []
        referring_assets: Set[str] = set()
        for cell in summary.cells:
            row_asset: str = _get_text(summary, f"A{_get_row(cell.address)}")
            for sheet_name in get_quoted_sheet_references(cell.formula or ""):
                sheet_asset: str = _get_text(_get_sheet(sheets, sheet_name), "H2")
                if sheet_asset != row_asset:
                    wrong_references.append(f"{cell.address} ({row_asset}) -> {sheet_name} ({sheet_asset})")
                referring_assets.add(row_asset)
        self.assertEqual(wrong_references, _NONE)
        self.assertEqual(referring_assets, _ASSETS)

    # In LibreOffice, the year summary of the Japanese tax report shows the balance of each asset at the end of the year (End Balance Crypto,
    # column E), which it reads from the sheet of the asset. Before, the row of B'1 showed the balance of B 1 (3 instead of 1.5).
    def test_japanese_summary_values(self) -> None:
        if LIBREOFFICE_SKIP_REASON is not None:
            self.skipTest(LIBREOFFICE_SKIP_REASON)
        sheets: Dict[str, List[List[str]]] = recalculate(self.report_2_path["jp_fifo_tax_report_jp.ods"], self.output_dir / Path("libreoffice"))
        asset_2_balance: Dict[str, Optional[float]] = {row[0]: get_number(row[4]) for row in sheets["2024_Summary"] if row and row[0] in _ASSET_2_TRADES}
        self.assertEqual(asset_2_balance, _ASSET_2_BALANCE)


if __name__ == "__main__":
    unittest.main()
