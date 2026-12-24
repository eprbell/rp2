<!--- Copyright 2021 eprbell --->

<!--- Licensed under the Apache License, Version 2.0 (the "License"); --->
<!--- you may not use this file except in compliance with the License. --->
<!--- You may obtain a copy of the License at --->

<!---     http://www.apache.org/licenses/LICENSE-2.0 --->

<!--- Unless required by applicable law or agreed to in writing, software --->
<!--- distributed under the License is distributed on an "AS IS" BASIS, --->
<!--- WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. --->
<!--- See the License for the specific language governing permissions and --->
<!--- limitations under the License. --->

# RP2 v1.7.2 Developer Guide
[![Static Analysis / Main Branch](https://github.com/eprbell/rp2/actions/workflows/static_analysis.yml/badge.svg)](https://github.com/eprbell/rp2/actions/workflows/static_analysis.yml)
[![Documentation Check / Main Branch](https://github.com/eprbell/rp2/actions/workflows/documentation_check.yml/badge.svg)](https://github.com/eprbell/rp2/actions/workflows/documentation_check.yml)
[![Unix Unit Tests / Main Branch](https://github.com/eprbell/rp2/actions/workflows/unix_unit_tests.yml/badge.svg)](https://github.com/eprbell/rp2/actions/workflows/unix_unit_tests.yml)
[![Windows Unit Tests / Main Branch](https://github.com/eprbell/rp2/actions/workflows/windows_unit_tests.yml/badge.svg)](https://github.com/eprbell/rp2/actions/workflows/windows_unit_tests.yml)
[![CodeQL/Main Branch](https://github.com/eprbell/rp2/actions/workflows/codeql-analysis.yml/badge.svg)](https://github.com/eprbell/rp2/actions/workflows/codeql-analysis.yml)
[![Ask DeepWiki](https://deepwiki.com/badge.svg)](https://deepwiki.com/eprbell/rp2)

## Table of Contents
* **[Introduction](#introduction)**
* **[License](#license)**
* **[Download](#download)**
* **[Setup](#setup)**
  * [Ubuntu Linux](#setup-on-ubuntu-linux)
  * [macOS](#setup-on-macos)
  * [Windows 10](#setup-on-windows-10)
  * [Other Unix-like Systems](#setup-on-other-unix-like-systems)
* **[Source Code](#source-code)**
* **[Development](#development)**
  * [Design Guidelines](#design-guidelines)
  * [Development Workflow](#development-workflow)
  * [Unit Tests](#unit-tests)
* **[Creating a Release](#creating-a-release)**
* **[Plugin Development](#plugin-development)**
  * [Adding a New Report Generator](#adding-a-new-report-generator)
  * [Adding a New Accounting Method](#adding-a-new-accounting-method)
  * [Adding Support for a New Country](#adding-support-for-a-new-country)
* **[Localization](#localization)**
* **[Frequently Asked Developer Questions](#frequently-asked-developer-questions)**

## Introduction
This document describes [RP2](https://github.com/eprbell/rp2) setup instructions, development workflow, design principles, source tree structure and plugin architecture.

## License
RP2 is released under the terms of Apache License Version 2.0. For more information see [LICENSE](LICENSE) or <http://www.apache.org/licenses/LICENSE-2.0>.

## Download
The latest RP2 source can be downloaded at: <https://github.com/eprbell/rp2>

## Setup
RP2 has been tested on Ubuntu Linux, macOS and Windows 10 but it should work on all systems that have Python version 3.10.0 or greater. Virtualenv is recommended for RP2 development.

### Setup on Ubuntu Linux
First make sure Python, pip and virtualenv are installed. If not, open a terminal window and enter the following commands:
```
sudo apt-get update
sudo apt-get install python3 python3-pip virtualenv
```

Then install RP2 Python package requirements:
```
cd <rp2_directory>
virtualenv -p python3 .venv
. .venv/bin/activate
.venv/bin/pip3 install -e '.[dev]'
```
### Setup on macOS
First make sure [Homebrew](https://brew.sh) is installed, then open a terminal window and enter the following commands:
```
brew update
brew install python3 virtualenv
```

Then install RP2 Python package requirements:
```
cd <rp2_directory>
virtualenv -p python3 .venv
. .venv/bin/activate
.venv/bin/pip3 install -e '.[dev]'
```
### Setup on Windows 10
First make sure [Python](https://python.org) 3.10 or greater is installed (in the Python installer window be sure to click on "Add Python to PATH"), then open a PowerShell window and enter the following commands:
```
python -m pip install virtualenv
```

Then install RP2 Python package requirements:
```
cd <rp2_directory>
virtualenv -p python .venv
.venv\Scripts\activate.ps1
python -m pip install -e ".[dev]"
```

If `activate.ps1` cannot be loaded because running scripts is disabled on the system, run `activate.bat` instead or change the PowerShell execution policy `Set-ExecutionPolicy RemoteSigned -Scope CurrentUser`.
### Setup on Other Unix-like Systems
* install python 3.10 or greater
* install pip3
* install virtualenv

Then install RP2 Python package requirements:
```
cd <rp2_directory>
virtualenv -p python3 .venv
.venv/bin/pip3 install -e '.[dev]'
```

## Source Code
The RP2 source tree is organized as follows:
* `.bumpversion.cfg`: bumpversion configuration;
* `CHANGELOG.md`: change log document;
* `config/`: config files for examples and tests;
* `CONTRIBUTING.md`: contribution guidelines;
* `docs/`: additional documentation, referenced from the README files;
* `.editorconfig`;
* `.gitattributes`;
* `.github/workflows/`: configuration of Github continuous integration;
* `.gitignore`;
* `input/`: examples and tests;
* `input/golden/`: expected outputs that RP2 tests compare against;
* `.isort.cfg`: isort configuration;
* `LICENSE`: license information;
* `Makefile`: alternative old-school build flow;
* `MANIFEST.in`: source distribution configuration;
* `mypy.ini`: mypy configuration;
* `.pre-commit-config.yaml`: pre-commit configuration;
* `.pylintrc`: pylint configuration;
* `pyproject.toml`: packaging configuration;
* `README.dev.md`: developer documentation;
* `README.md`: user documentation;
* `setup.cfg`: static packaging configuration file;
* `setup.py`: dynamic packaging configuration file;
* `src/rp2`: RP2 code, including classes for transactions, gains, tax engine, balances, logger, ODS parser, etc.;
* `src/locales`: RP2 localization data;
* `src/rp2/plugin/accounting_method/`: accounting method plugins;
* `src/rp2/plugin/country/`: country plugins/entry points;
* `src/rp2/plugin/report/`: report generator plugins;
* `src/rp2/plugin/report/data/`: spreadsheet templates that are used by the builtin report plugins;
* `src/rp2/plugin/report/<country>`: country-specific report generator plugins;
* `src/stubs/`: RP2 relies on third-party libraries, some of which don't have typing information, so it is added here;
* `tests/`: unit tests.

## Development
Read the [Contributing](CONTRIBUTING.md) document on pull requests guidelines.

### Design Guidelines
RP2 code adheres to these principles:
* user privacy is of paramount importance: user data never leaves the user's machine and no network calls are allowed.
* all identifiers have [descriptive names](https://realpython.com/python-pep8/#how-to-choose-names);
* immutability:
  * global variables have upper case names, are initialized where declared and are never modified afterwards;
  * generally data structures are read-only (the only exceptions are for data structures that would incur a major complexity increase without write permission: e.g. AVL tree node):
    * class fields are private (prepended with double-underscore). Fields that need public access have a read-only property. Write-properties are not used;
    * @dataclass classes have `frozen=True`;
* data encapsulation: all data fields are private (prepended with double-underscore):
  * for private access nothing else is needed;
  * for protected access add a read-only property starting with single underscore or an accessor function starting with `_get_`;
  * for public access add a read-only property starting with no underscore or an accessor function starting with `get_`;
* runtime checks: parameters of public functions are type-checked at runtime:
  * `Configuration.type_check_*()` for primitive types;
  * `<class>.type_check()` for classes;
* type hints: all variables and functions have Python type hints (with the exception of local variables, for which type hints are optional);
* no id-based hashing: classes that are added to dictionaries and sets redefine `__eq__()`, `__neq__()` and `__hash__()`;
* encapsulated math: all high-precision math is done via `RP2Decimal` (a subclass of Decimal), to ensure the correct precision is used throughout the code. `RP2Decimal` instances are never mixed with other types in expressions;
* tax dates: the dates and years used by tax logic (tax years, the accounting method of each year, holding periods, the `-f` and `-t` filters, the per-wallet switch, report dates) come from `AbstractEntry.tax_date` and `tax_year`, or from `Configuration.get_tax_date()` and `get_tax_year()` for other timestamps. They use the time zone of the country section, if any: never use `timestamp.date()` or `timestamp.year` for tax logic (e.g. with `America/New_York`, `2025-01-01T03:00:00Z` is on December 31st, 2024). Timestamps themselves are never modified, and transactions are ordered by instant;
* f-strings only: every time string interpolation is needed, f-strings are used;
* no raw strings (unless they occur only once): use global constants instead;
* logging: logging is done via the `logger` module;
* no unnamed tuples: dataclasses or named tuples are used instead;
* one class per file (with exceptions for trivial classes);
* files containing a class must have the same name as the class (but lowercase with underscores): e.g. class AbstractEntry lives in file abstract_entry.py;
* abstract class names start with `Abstract`;
* no imports with `*`.

### Development Workflow
RP2 uses pre-commit hooks for quick validation at commit time and continuous integration via Github actions for deeper testing. Pre-commit hooks invoke: flake8, black, isort, pyupgrade and more. Github actions invoke: mypy, pylint, bandit, unit tests (on Linux, Mac and Windows), markdown link check and more.

While every commit and push is automatically tested as described, sometimes it's useful to run some of the above commands locally without waiting for continuous integration. Here's how to run the most common ones:
* run unit tests: `pytest --tb=native --verbose`
* type check: `mypy src tests`
* lint: `pylint -r y src tests/*.py`
* security check: `bandit -r src`
* reformat code: `black src tests`
* sort imports: `isort .`
* update local pre-commit repos: `pre-commit autoupdate; pre-commit install`
* run pre-commit tests without committing: `pre-commit run --all-files`

Logs are stored in the `log` directory. To generate debug logs, prepend the command line with `LOG_LEVEL=DEBUG`, e.g.:
```
LOG_LEVEL=DEBUG rp2_us -o output -p crypto_example_ config/crypto_example.ini input/crypto_example.ods
```

### Unit Tests
RP2 has considerable unit test coverage to reduce the risk of regression. Unit tests are in the [tests](tests) directory. Please add unit tests for any new code.

Many tests compare the reports with the golden files of `input/golden/` (the `test_ods_output_diff*.py` tests, with [ods_diff.py](tests/ods_diff.py)). The comparison has limits:
* numbers are converted to floating point and rounded to 13 decimals (RP2's precision): differences beyond that, or beyond about 15 significant digits, aren't seen;
* a hyperlink is compared by the text it shows, not by its target (the sheet and row it points to);
* a formula is compared as text: matching a golden file doesn't show that the formula is valid, or what it computes.

So a golden file records what RP2 produced when it was made, not that it's right: a repair that changes a report also needs a test that checks the right result independently of the golden files. These tests cover what the comparison doesn't:
* formulas: every formula of every golden report is well formed ([test_report_formulas.py](tests/test_report_formulas.py)), and so are the formulas built with text from the input ([test_report_input_text.py](tests/test_report_input_text.py));
* what formulas compute: LibreOffice recalculates the Open Positions report after the test enters prices, and the test checks the values (e.g. the totals of each holder with only some prices entered) ([test_report_values.py](tests/test_report_values.py), with [spreadsheet_values.py](tests/spreadsheet_values.py)). These tests need LibreOffice: without it they are skipped, unless the environment variable `RP2_REQUIRE_LIBREOFFICE` is set. The Ubuntu jobs of CI install it; on Ubuntu or Debian, `sudo apt-get install libreoffice-calc`;
* hyperlink targets: [test_full_report_links.py](tests/test_full_report_links.py) and [test_report_input_text.py](tests/test_report_input_text.py);
* results, computed independently of RP2's engine: an independent model of per-wallet application on generated histories, which also checks the cells of the reports ([test_per_wallet_model.py](tests/test_per_wallet_model.py)), invariants on generated histories ([test_per_wallet_properties.py](tests/test_per_wallet_properties.py)), and opening allocation scenarios computed by hand, with sales after the switch ([test_opening_allocation_matrix.py](tests/test_opening_allocation_matrix.py)).

The comment at the top of the model, property and allocation tests says what their inputs cover (e.g. the generated histories have no purchase on February 29th). When a repair concerns a kind of input that they don't cover, add it to them, as well as a test of the repair.

Tests that check that the results don't depend on the computer's own time zone (e.g. [test_tax_dates.py](tests/test_tax_dates.py)) set it with [computer_time_zones.py](tests/computer_time_zones.py), on Unix only. It uses POSIX time zone strings (e.g. `CST6CDT,M3.2.0,M11.1.0` for US Central time), which don't need the system's time zone data, and fails if a time zone doesn't take effect. Don't set the computer's time zone to an IANA name (e.g. `America/Chicago`) in a test: without time zone data, the C library silently uses UTC, and the test passes without testing the time zone.

## Creating a Release
This section is for project maintainers.

To create a new release:
* add a section named as the new version in CHANGELOG.md
* use the output of `git log` to collect significant changes since last version and add them to CHANGELOG.md as a list of brief bullet points
* `git add CHANGELOG.md`
* `git commit -m "Updated with latest changes" CHANGELOG.md`
* `bumpversion patch` (or `bumpversion minor` or `bumpversion major`)
* `git push`
* wait for all tests to pass successfully on Github
* add a tag in Github (named the same as the version but with a `v` in front, e.g. `v1.0.4`):  click on "Releases" and then "Draft a new release"

To create a Pypi distribution:
* `make distribution`
* `make upload_distribution`

## Plugin Development
RP2 has a plugin architecture for countries, report generators and accounting methods, which makes it extensible for new use cases.

### Adding a New Report Generator
Report generator plugins translate data structures that result from tax computation into output. Writing a new report generator plugin is quite easy: the [tax_report_us](src/rp2/plugin/report/us/tax_report_us.py) generator is a simple example, the [rp2_full_report](src/rp2/plugin/report/rp2_full_report.py) one is more comprehensive.

Report generator plugins are discovered by RP2 at runtime and they must adhere to the conventions shown below. To add a new plugin follow this procedure:
* if the new plugin is not country-specific, add a new Python file in the `src/rp2/plugin/report/` directory and give it a meaningful name
* if the new plugin is country-specific, add a new Python file in the `src/rp2/plugin/report/<country>` directory and give it a meaningful name (where `<country>` is a 2-letter country code adhering to the [ISO 3166-1 alpha-2](https://en.wikipedia.org/wiki/ISO_3166-1_alpha-2) format)
* the `get_report_generators()` method in `src/rp2/plugin/country/<country>.py` should be updated such that it returns the new report generator (its name in `src/rp2/plugin/report`, e.g. `us.tax_report_us`). Users can also choose the report generators with the `generators` field of the config file (see [input files](docs/input_files.md#the-config-file));
* for each report returned by the `get_report_generators()` method in `src/rp2/plugin/country/<country>.py` a corresponding ods template spreadsheet should be available in `src/rp2/plugin/report/data/<country>`. Already existing templates could be used as a starting point e.g. for an a modified "open positions" report, a copy of `src/rp2/plugin/report/data/us/template_open_positions_en.ods` could be used. A copy keeps the authoring metadata that LibreOffice saves in the file (e.g. the name of the printer, the editing time and a thumbnail of the original), and reports copy the printer settings and the thumbnail of their template: before committing a new or edited template, remove that metadata with `python tests/template_metadata.py --clean <template>` (the sheets, formulas and styles don't change; without `--clean` it lists the metadata). Note there are various rp2 specific styles that can be changed, e.g. to change the currency symbol displayed
* import the following (plus any other RP2 or Python package you might need):
```
from typing import Dict

from rp2.abstract_country import AbstractCountry
from rp2.computed_data import ComputedData
from rp2.entry_types import TransactionType
from rp2.gain_loss import GainLoss
from rp2.gain_loss_set import GainLossSet
```
* Optionally, RP2 provides a logger facility:
```
from logger import LOGGER
```
* Add a class named `Generator`, deriving from `AbstractReportGenerator` or `AbstractODSGenerator` (if generating a .ods file):
```
class Generator(AbstractReportGenerator):
```
* Add a `generate()` method to the class with the following signature:
```
    def generate(
        self,
        country: AbstractCountry,
        accounting_method: str,
        asset_to_computed_data: Dict[str, ComputedData],
        output_dir_path: str,
        output_file_prefix: str,
        from_date: date,
        to_date: date,
        generation_language: str,
    ) -> None:
```
* write the body of the `generate()`. The parameters are:
  * `country`: instance of [AbstractCountry](src/rp2/abstract_country.py); see [Adding Support for a New Country](#adding-support-for-a-new-country) for more details;
  * `accounting_method`: string name of the accounting method used to compute the taxes. This is for purposes of generation only (it can be emitted in the output);
  * `asset_to_computed_data`: dictionary mapping user assets (i.e. cryptocurrency) to the computed tax data for that asset. For each user asset there is one instance of [ComputedData](src/rp2/computed_data.py);
  * `output_dir_path`: directory in which to write the output. The command line passes a temporary directory inside its output directory (`-o`), and moves the files written there into the output directory only when every generator of the run succeeds (see [staged_output.py](src/rp2/staged_output.py)): write only in `output_dir_path`;
  * `output_file_prefix`: prefix to be prepended to the output file name;
  * `from_date`: filter out transactions before this date. This is for generation purposes only (it can be emitted in the output): the computed data is already time-filtered;
  * `to_date`: filter out transactions after this date. This is for generation purposes only (it can be emitted in the output): the computed data is already time-filtered;
  * `generation_language`: language to use for generation. This is a hint and, depending on the nature of the plugin it can be used or ignored: e.g.
    * the tax_report_us plugin ignores `generation_language` because it generates a 8849-sytle report that has no use outside the US (so only English is used)
    * the rp2_full_report plugin uses `generation_language` because it generates a generic report that can be useful in any country (so it has to be localization-friendly)
* if an output file is a record that the user may have to keep (e.g. the [opening allocation report](docs/output_files.md#opening-allocation-report-unused-basis-at-the-switch)), override `get_kept_output_file_paths()` to return its path, for the same parameters as `generate()`: the command line never deletes or overwrites it, and a run of the generator renames the file of an earlier run with the time it was written (a run without the generator leaves it as it is). By default no file is kept: each run replaces the files of the earlier run with the same names;
* if the generator derives from `AbstractODSGenerator`, it writes cells with `_fill_cell()`. Only a `Formula` (from [abstract_ods_generator.py](src/rp2/plugin/report/abstract_ods_generator.py)) is written as a formula: `_fill_cell(sheet, 3, 4, Formula("=SUM(E4:E9)"))`. Any other value is written as it is, so text from the input stays text, even if it starts with `=` (e.g. a note `=1+1` shows `=1+1`, not 2). Text in a formula goes through `get_formula_string()`, which puts it in quotes and doubles its quotes (`buy"id` is `"buy""id"`), a sheet through `get_sheet_reference()`, and a link to a row of a sheet through `get_row_hyperlink()`. A sheet named after input text (e.g. an asset) gets its name from `get_sheet_name()`, the name that ezodf gives it, so that formulas and links find it.

Report plugin output can be localized in many languages (see the [Localization](#localization) section for more on this): for an example of a localization-aware plugin see [rp2_full_report](src/rp2/plugin/report/rp2_full_report.py).

**NOTE**: If you're interested in adding support for a new report generator, open a [PR](CONTRIBUTING.md).

### Adding a New Accounting Method
Accounting method plugins modify the behavior of the tax engine. They pair in/out lots according to the given accounting algorithm: [FIFO](src/rp2/plugin/accounting_method/fifo.py), [LIFO](src/rp2/plugin/accounting_method/lifo.py), and [HIFO](src/rp2/plugin/accounting_method/hifo.py) are examples of accounting method plugins.

In RP2 there are two accounting method flavors:
* Chronological: these methods sort the in-lots based on their chronological order and have O(n) complexity. FIFO is an example of this type.
* Feature-dependent: these methods sort in-lots by a feature of each in-lot, such as its spot price (HIFO and LOFO), its cost basis per unit (HIFO_BASIS and LOFO_BASIS) or its acquisition date (LIFO, newest first), with the tie rule of `get_lot_sort_key()` (see below), and have O(n*log(n)) complexity. HIFO (Highest In, First Out) is an example of this type: it takes first the lot with the highest spot price.

The RP2 accounting engine automatically provides the following common functionality for all plugins:
* ensure the date of the selected acquired lot is always before or on the date of the sold lot;
* lot iteration, sorting, pairing and fractioning;
* partial lot management: this occurs when a lot amount cannot be used fully;
* lot disambiguation: this occurs when lots have the same timestamp;
* accounting method change year over year: this occurs when the user changes accounting method with the `-m` option.

Accounting method plugins are used in both application modes (see [universal and per-wallet application](docs/user_faq.md#do-accounting-methods-use-universal-or-per-wallet-application)). The application policy of the country chooses the mode of each year:
* universal application (`compute_tax()` in [tax_engine.py](src/rp2/tax_engine.py), with [AccountingEngine](src/rp2/accounting_engine.py)): there is one queue for each coin across every wallet and exchange, and the accounting method is applied to each such queue;
* per-wallet application (`compute_tax_per_wallet()` in [tax_engine.py](src/rp2/tax_engine.py)): universal application until the first per-wallet year (the switch); at the switch [UnusedBasisAllocator](src/rp2/unused_basis_allocator.py) assigns the lots that are still unused to the wallets that hold the coin; after the switch [TransferAnalyzer](src/rp2/transfer_analyzer.py) processes the transactions in one chronological pass, with one queue for each coin in each wallet (a wallet is an exchange/holder pair, see [Account](src/rp2/account.py)), and the method of each year applies to both sales and transfers. Transferred lots keep their original acquisition date, so chronological methods are replaced by feature-based equivalents that sort lots by that date (e.g. [AcquisitionDateFifo](src/rp2/acquisition_date_fifo.py) for FIFO); feature-based methods are used as they are. This rule is in [per_wallet_accounting_method.py](src/rp2/per_wallet_accounting_method.py), used by both the transfer analyzer and the allocator, and method names become methods only in [accounting_method_loader.py](src/rp2/accounting_method_loader.py).

Both modes take coins from lots with the same rules, in [lot_consumption.py](src/rp2/lot_consumption.py): `take_lots()` selects the lots in the order of the accounting method, takes them partially or whole and records the coins left in each lot, and `pair_with_lots()` turns each piece taken into a gain/loss. The modes differ only in the lots they let `take_lots()` choose from: universal application passes the lots acquired up to the taxable event in any wallet (`AccountingEngine.take()`), per-wallet application only the lots of the wallet that sells or sends the coins (`PerWalletTransactions.take()`). Transfers between wallets (where the coins arrive and the return of coins at the end of round trips) are handled by the transfer analyzer.

The coins that arrive in a wallet, with a transfer or with the allocation at the switch, become derived lots: artificial in-transactions that `InTransaction.create_derived_lot()` creates from the lot they come from (their `from_lot`), with its acquisition date and each of its fiat values prorated by units. E.g. 0.4 units of a lot of 1 unit bought for $100 plus a $1 fee cost $40 plus a $0.40 fee. `fiat_in_with_fee`, the cost basis, is prorated like the others rather than recomputed: the input can state a total that differs from `fiat_in_no_fee` + `fiat_fee`. These values are not input: the checks of the input values (e.g. that they are not zero) don't apply to them, and they can be smaller than RP2Decimal's 13 decimals (0.000000001 units of a lot bought at $0.00001 per unit cost $0.00000000000001). An error in creating a derived lot names its wallet and instant, and the lot it comes from by unique id, wallet and input row.

Accounting method plugins are discovered by RP2 at runtime and they must adhere to the conventions shown below. To add a new plugin follow this procedure:
* add a new Python file to the `src/rp2/plugin/accounting_method/` directory and give it a meaningful name (like fifo.py)
* For chronological accounting methods:
  * import the following (plus any other RP2 or Python package you might need):
    ```
    from rp2.abstract_accounting_method import (
        AbstractChronologicalAccountingMethod,
        AcquiredLotCandidatesOrder,
    )
    ```
  * Add a class named `AccountingMethod`, deriving from `AbstractChronologicalAccountingMethod`:
    ```
    class AccountingMethod(AbstractChronologicalAccountingMethod):
    ```
  * Add a `lot_candidates_order()` method to the class with the following signature:
    ```
    def lot_candidates_order(self) -> AcquiredLotCandidatesOrder:
    ```
  * write the body of the method: it should return either `AcquiredLotCandidatesOrder.OLDER_TO_NEWER` or `AcquiredLotCandidatesOrder.NEWER_TO_OLDER`, depending on whether the desired chronological order is ascending or descending. With `OLDER_TO_NEWER` (as in FIFO) the lots that have no coins left are always the oldest ones, and each search for a lot starts after them. With `NEWER_TO_OLDER` each search goes through the newest lots that have no coins left, so on long histories a feature-based method is faster: the built-in LIFO is one (see [lifo.py](src/rp2/plugin/accounting_method/lifo.py)). Per-wallet application uses the built-in LIFO in place of a `NEWER_TO_OLDER` plugin (see [per_wallet_accounting_method.py](src/rp2/per_wallet_accounting_method.py)).

* For feature-based accounting methods:
  * import the following (plus any other RP2 or Python package you might need):
    ```
    from rp2.abstract_accounting_method import (
        AbstractFeatureBasedAccountingMethod,
        FeatureSortKey,
        get_lot_sort_key,
    )
    from rp2.in_transaction import InTransaction
    ```
  * Add a class named `AccountingMethod`, deriving from `AbstractFeatureBasedAccountingMethod`:
    ```
    class AccountingMethod(AbstractFeatureBasedAccountingMethod):
    ```
  * Add a `sort_key()` method to the class with the following signature:
    ```
    def sort_key(self, lot: InTransaction) -> FeatureSortKey:
    ```
  * write the body of the method: it should return `get_lot_sort_key(feature, lot)`, where `feature` is the `RP2Decimal` the method sorts lots by, lowest first: e.g. HIFO returns `get_lot_sort_key(-lot.spot_price, lot)`, so the highest price comes first. Lots with the same feature follow the tie rule of `get_lot_sort_key()`: the acquisition date and the input row of their original lot (pass `newest_first=True` to reverse them, as LIFO does), then, for pieces of the same original lot, the arrival in the wallet and the order in which RP2 created them. So in per-wallet application the lots that transfers and the allocation at the switch create keep the order of the lots they come from. Plugins that return an `AcquiredLotSortKey` (the key of RP2 1.7.2) still work, but they break ties with the timestamp and row of the lot itself, which for those lots are the arrival time in the wallet and a negative number.

**NOTE**: If you're interested in adding support for a new accounting method, open a [PR](CONTRIBUTING.md).

### Adding Support for a New Country
RP2 has built-in support for the US but it also has infrastructure to support other countries. The abstract superclass of country plugins is [AbstractCountry](src/rp2/abstract_country.py), which captures the following:
* country code (2-letter string in [ISO 3166-1 alpha-2](https://en.wikipedia.org/wiki/ISO_3166-1_alpha-2) format);
* currency code (3-letter string in [ISO 4217](https://en.wikipedia.org/wiki/ISO_4217) format);
* long term capital gain period in days (e.g. for the US it's 365), used by the default holding period rule (`is_long_term_capital_gain()`): a gain is long-term if at least that many days (24-hour periods) passed between the acquisition and the disposal. The US overrides the rule to compare calendar dates;
* accepted accounting methods;
* accepted report generators;
* default language for the country;
* application policy (`get_application_policy()`): the application modes (universal, per-wallet) allowed in each year and the default one. The default policy is universal application in every year; the US uses per-wallet application from 2025, configured in the `country.us` section of the config file (see [supported countries](docs/supported_countries.md#usa));
* the rules of per-wallet application (`get_per_wallet_policy()`), for countries whose application policy allows it: an [AbstractPerWalletPolicy](src/rp2/per_wallet_policy.py) with the allocation rule at the switch (how the lots not yet used are assigned to the wallets, given the rule configured for the coin) and the method that orders the lots of a wallet. Shared code applies these rules with shared mechanics (lot matching, filling the wallets, reports) and never falls back to the rules of another country: a country that allows per-wallet application without returning its rules stops with an error. The US rules are in `USPerWalletPolicy` (us.py): the global allocation of Rev. Proc. 2024-28, and FIFO and LIFO by the acquisition date of the original lot;
* the warning logged when no tax time zone is configured (`get_missing_tax_timezone_warning()`), if any: without one, the date of each transaction is the date of its timestamp, in the time zone of the timestamp. The default is no warning; the US warns that dates near midnight can differ from the taxpayer's;
* transfer fee treatment (`get_transfer_fee_treatment()`): how the coins paid as the fee of a transfer between the taxpayer's own wallets are treated. RP2 supports `TransferFeeTreatment.DISPOSAL` for now (the fee coins are disposed of, with a gain or loss), which all the built-in plugins state;
* the treatments of a crypto-to-crypto exchange whose transactions are linked in the input (see [linked_exchange.py](src/rp2/linked_exchange.py), which applies them to the input data before the computation), by the tax date of the exchange: where its costs go (`get_exchange_cost_treatment()`: `ExchangeCostTreatment.ACQUISITION`, the default, keeps the fees of the purchase in the cost basis of the coin received, as without the link; `DISPOSITION` subtracts the costs from the amount realized of the sale), and, for the purpose of a withholding, what the units that the broker withheld from the units received are (`get_withholding_treatment()`: `WithholdingTreatment.CRYPTO_FEE`, the default, keeps them a crypto fee paid with units held before, as without the withholding, and RP2 warns; `WITHHELD_FEE` makes them units received that pay a fee of the exchange, with no gain or loss; `WITHHELD_TAX` makes them units received that pay a tax, which isn't a cost). The US uses `DISPOSITION`, `WITHHELD_FEE` for service fees and `WITHHELD_TAX` for backup withholding from 2025.

 To add a new plugin follow this procedure:
* add a new Python file to the `src/rp2/plugin/country/` directory and name it after the ISO 3166-1 alpha-2, 2-letter code for the country (e.g. us.py or jp.py);
* add a class named as the ISO 3166-1 alpha-2, 2-letter code for the country (all uppercase), deriving from AbstractCountry;
* in the constructor invoke the superclass constructor passing in country code and currency code;
* add the `get_long_term_capital_gain_period()` method with the appropriate value. If there is no long-term capital gains, return `sys.maxsize`;
* `get_default_accounting_method()` method returning accounting method to use if the user doesn't specify one on the command line (e.g. for the US case it's `"fifo"`);
* `get_accounting_methods()` method returning a set of accounting methods that are accepted in the country (e.g. `{"fifo", "lifo", "hifo"}`);
* `get_report_generators()`: method returning a set of report generators to use if the user doesn't specify them on the command line;
* `get_default_generation_language()`: method returning the default language (in [ISO 639-1](https://en.wikipedia.org/wiki/List_of_ISO_639-1_codes) format) to use at report generation if the user doesn't specify it on the command line;
* `get_transfer_fee_treatment()`: method returning how the country treats the fee of a transfer between the taxpayer's own wallets (e.g. `TransferFeeTreatment.DISPOSAL`). It has no default: RP2 doesn't assume the treatment of another country;
* optionally, `is_long_term_capital_gain()` if the country measures the holding period differently from the default, and `get_application_policy()` if the country requires per-wallet application in some years, together with `get_per_wallet_policy()`, which returns the rules of per-wallet application in the country (see the US plugin), `get_missing_tax_timezone_warning()`, and `get_exchange_cost_treatment()` and `get_withholding_treatment()` for linked exchanges;
* `rp2_entry()` global function calling `rp2_main()` and passing it an instance of the new country class (in fact technically subclasses of `AbstractCountry` are entry points, not plugins).

As an example see the [us.py](src/rp2/plugin/country/us.py) file.

RP2 checks the plugin when it starts, before reading the command line and the input, and when a `Configuration` is created (see [country_plugin_check.py](src/rp2/country_plugin_check.py)). Each method without arguments must be implemented, if it has no default, and return what is documented above, and the per-wallet policy, if any, must implement its methods and map each accounting method of the country to a feature-based one (an `AbstractFeatureBasedAccountingMethod`). Otherwise RP2 stops with an error that names the method to implement or correct: e.g. `Country plugin XX ('xx') doesn't implement get_transfer_fee_treatment(), which every country plugin must implement`. The methods whose result depends on their arguments (`is_long_term_capital_gain()`, the treatments of linked exchanges and the per-wallet policy's `get_allocation_rule()`) are checked where they're called, with the same kind of error.

Finally add a console script to [setup.cfg](setup.cfg) pointing the new country rp2_entry (see the US example in the console_scripts section of setup.cfg).

## Localization
RP2 supports generation of tax reports in any language via the Babel Python package. For example the JP country plugin accepts the rp2_full_report and the open_positions report generators. The user can use the `-g` command line option to generate Japanese taxes in English, Japanese, or any language for which there are translations (the argument to `-g` is a [ISO 639-1](https://en.wikipedia.org/wiki/List_of_ISO_639-1_codes) format, 2-letter string). Translatable strings are enclosed in the code with `_(...)` (see examples in the [rp2_full_report](src/rp2/plugin/report/rp2_full_report.py) plugin).

Localizable strings and their translations are kept in the `src/rp2/locales` directory and here's how to manage them, when strings change in the code:
* generate the main message catalog (locales/messages.pot):
  ```pybabel extract . -o src/rp2/locales/messages.pot --no-wrap --sort-output --copyright-holder=eprbell --project=rp2 --version=`cat .bumpversion.cfg | grep "current_version =" | cut -f3 -d " "` --no-location src ```
* manage language-specific catalogs (which are generated from src/rp2/locales/messages.pot): this step updates locales/&lt;language&gt;/LC_MESSAGES/messages.po:
  * if the .po file doesn't exist, add support for a new language by creating a new translation catalog:

    ```pybabel init --no-wrap -l ja -i src/rp2/locales/messages.pot -d src/rp2/locales```
  * or if the .po file already exists, update the catalog for a language:

     ```pybabel update -i src/rp2/locales/messages.pot -d src/rp2/locales --no-wrap```

* manually translate any new strings: open src/rp2/locales/&lt;language&gt;/LC_MESSAGES/messages.po and add the missing translations in `msgstr` lines. If you don't know how to translate strings for a language leave them blank: the reports in that language show a string without translation in English. E.g. the strings of the opening allocation report have no translations, since only the US generates it, with an English template.

* check for `fuzzy`-marked translations in src/rp2/locales/&lt;language&gt;/LC_MESSAGES/messages.po: sometimes Babel marks a translation as `fuzzy` in the .po file. Such entries must be reviewed manually for correctness and then the `fuzzy` comment must be removed (otherwise that translation doesn't get included at runtime).

* compile the .po file into the final binary format (.mo): this step updates src/rp2/locales/&lt;language&gt;/LC_MESSAGES/messages.mo:

  ```pybabel compile -d src/rp2/locales```

* run [test_locales.py](tests/test_locales.py): it checks that messages.pot has every string of the code, that every .po file has the strings of messages.pot, without `fuzzy` translations, and that every .mo file has the translations of its .po file.


## Frequently Asked Developer Questions
Read the [frequently asked developer questions](docs/developer_faq.md).
