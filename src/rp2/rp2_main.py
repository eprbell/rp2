# Copyright 2021 eprbell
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

import cProfile
import os
import sys
from argparse import SUPPRESS, ArgumentParser, Namespace, RawTextHelpFormatter
from datetime import date
from importlib import import_module
from pathlib import Path
from pkgutil import iter_modules
from types import ModuleType
from typing import Dict, Iterator, List, Optional, Set

from prezzemolo.avl_tree import AVLTree

from rp2.abstract_accounting_method import AbstractAccountingMethod
from rp2.abstract_country import AbstractCountry
from rp2.abstract_report_generator import AbstractReportGenerator, check_output_file_prefix
from rp2.abstract_transaction import AbstractTransaction
from rp2.accounting_engine import AccountingEngine, get_accounting_method_years
from rp2.accounting_method_loader import ACCOUNTING_METHOD_PACKAGE, load_accounting_method
from rp2.application_policy import ApplicationMode
from rp2.balance import BalanceSet
from rp2.computed_data import ComputedData
from rp2.configuration import MAX_DATE, MIN_DATE, REPORT_GENERATOR_PACKAGE, Configuration
from rp2.country_plugin_check import check_country_plugin
from rp2.input_data import InputData
from rp2.intra_transaction import IntraTransaction
from rp2.linked_exchange import LinkedExchange, apply_linked_exchanges, resolve_linked_exchanges
from rp2.localization import set_generation_language
from rp2.logger import LOG_FILE, LOGGER
from rp2.ods_parser import open_ods, parse_ods
from rp2.per_wallet_configuration import get_timezone_data_source
from rp2.rp2_decimal import ZERO, RP2Decimal
from rp2.rp2_error import RP2RuntimeError, RP2TypeError, RP2ValueError
from rp2.staged_output import StagedOutput
from rp2.tax_engine import compute_tax, compute_tax_per_wallet

_VERSION: str = "1.7.2"


def rp2_main(country: AbstractCountry) -> None:
    if "RP2_ENABLE_PROFILER" in os.environ:
        cProfile.runctx("_rp2_main_internal(country)", globals(), locals())
    else:
        _rp2_main_internal(country)


def _rp2_main_internal(country: AbstractCountry) -> None:  # pylint: disable=too-many-branches
    args: Namespace
    assets: List[str]
    parser: ArgumentParser

    AbstractCountry.type_check("country", country)
    # The country plugin is checked before it's used, e.g. by the argument parser for its defaults (see check_country_plugin()).
    try:
        check_country_plugin(country)
    except RP2TypeError as exc:
        LOGGER.error("%s", exc)
        sys.exit(1)

    parser = _setup_argument_parser(country)
    args = parser.parse_args()
    # PREFIX is prepended to the file names of the reports: it can't name a directory, a drive or a stream of a file (see
    # check_output_file_prefix()), which would put the reports outside the output directory of -o, where the reports of a run are checked and
    # kept (see StagedOutput).
    try:
        check_output_file_prefix(args.prefix)
    except RP2ValueError as exc:
        parser.error(f"argument -p/--prefix: {exc}")

    set_generation_language(args.generation_language)

    _setup_paths(parser=parser, configuration_file=args.configuration_file, input_file=args.input_file, output_dir=args.output_dir)

    # On certain platforms the mpdecimal system library is missing (see details at: https://github.com/eprbell/rp2/issues/25).
    try:
        import _decimal as _  # pylint: disable=import-outside-toplevel
    except ImportError:
        LOGGER.error("The `mpdecimal` library is a required system dependency for RP2, but Python was not able to locate it.")
        sys.exit(1)

    try:
        LOGGER.info("Country: %s", country.country_iso_code)
        LOGGER.info("Generation Language: %s", args.generation_language)

        configuration: Configuration = Configuration(
            configuration_path=args.configuration_file,
            country=country,
            from_date=args.from_date,
            to_date=args.to_date,
            allow_negative_balances=args.allow_negative_balances,
        )
        LOGGER.debug("Configuration object: %s", configuration)
        _log_tax_timezone(configuration, country)

        years_2_accounting_method_names: Dict[int, str] = configuration.years_2_accounting_method_names
        if args.method and configuration.years_2_accounting_method_names:
            LOGGER.error(
                "Accounting method cannot be defined both via -m command line option and 'accounting_methods' section in configuration file: "
                "use only one of them."
            )
            sys.exit(1)
        elif not args.method and configuration.years_2_accounting_method_names:
            years_2_accounting_method_names = configuration.years_2_accounting_method_names
        elif args.method and not configuration.years_2_accounting_method_names:
            years_2_accounting_method_names = {MIN_DATE.year: args.method}
        else:  # neither is defined
            years_2_accounting_method_names = {MIN_DATE.year: country.get_default_accounting_method()}

        years_2_accounting_methods: AVLTree[int, AbstractAccountingMethod] = AVLTree()
        for year, accounting_method_name in years_2_accounting_method_names.items():
            accounting_method: AbstractAccountingMethod = _load_accounting_method(accounting_method_name)
            years_2_accounting_methods.insert_node(year, accounting_method)
        if len(years_2_accounting_method_names) == 1:
            LOGGER.info("Accounting method: %s", next(iter(years_2_accounting_method_names.values())))
        else:
            # The years of each method, as the engine applies them (e.g. "2024-2025: FIFO, 2026+: HIFO").
            LOGGER.info(
                "Accounting methods: %s",
                ", ".join(method_years.get_description() for method_years in get_accounting_method_years(years_2_accounting_method_names)),
            )

        accounting_engine: AccountingEngine = AccountingEngine(years_2_methods=years_2_accounting_methods)

        LOGGER.info("Configuration file: %s", args.configuration_file)

        if args.plugin:
            LOGGER.error("Command line option '-l' or '--plugin' has been deprecated: use the 'generators' section in the configuration file instead.")
            sys.exit(1)

        if args.asset:
            assets = [args.asset]
        else:
            assets = list(configuration.assets)
        assets.sort()

        asset_to_computed_data: Dict[str, ComputedData] = {}
        asset: str

        LOGGER.info("Input file: %s", args.input_file)
        input_file_handle: object = open_ods(configuration=configuration, input_file_path=args.input_file)
        # With the columns of linked exchanges, the sheets of all the assets are read, also with -a: the two sides of an exchange are in the
        # sheets of different assets (see linked_exchange.py). Only the assets of the report are computed.
        read_assets: List[str] = sorted(set(assets) | configuration.assets) if configuration.has_exchange_links else assets
        if args.asset and configuration.has_exchange_links:
            LOGGER.info("Reading the sheets of all the assets to find the linked exchanges of %s", args.asset)
        read_asset_2_input_data: Dict[str, InputData] = {}
        for asset in read_assets:
            input_data: InputData = parse_ods(configuration=configuration, asset=asset, input_file_handle=input_file_handle)
            LOGGER.debug("InputData object: %s", input_data)
            read_asset_2_input_data[asset] = input_data
        if configuration.has_exchange_links:
            linked_exchanges: List[LinkedExchange] = resolve_linked_exchanges(read_asset_2_input_data)
            LOGGER.info("Linked exchanges: %d", len(linked_exchanges))
            # The country decides what the links change: e.g. in the US, from 2025, the costs of an exchange reduce the amount realized of
            # its sale instead of being part of the cost basis of its purchase.
            read_asset_2_input_data = apply_linked_exchanges(country, read_asset_2_input_data, linked_exchanges)
        # The application mode of every asset is resolved (and the configuration checked against it) before any computation starts.
        asset_2_input_data: Dict[str, InputData] = {asset: read_asset_2_input_data[asset] for asset in assets}
        report_end_date = _get_report_end_date(configuration, asset_2_input_data)
        LOGGER.info("Report end: %s (%s)", report_end_date, _describe_report_end(configuration, args.asset))
        if args.asset:
            _warn_if_report_ends_before_the_switch(configuration, country, asset_2_input_data[args.asset], report_end_date)
        asset_2_per_wallet_start_year: Dict[str, Optional[int]] = {}
        for asset in assets:
            asset_2_per_wallet_start_year[asset] = _get_per_wallet_start_year(configuration, country, asset_2_input_data[asset], report_end_date)
        _check_accounting_method_years(years_2_accounting_method_names, asset_2_input_data, asset_2_per_wallet_start_year)

        for asset in assets:
            LOGGER.info("Processing %s", asset)
            input_data = asset_2_input_data[asset]
            per_wallet_start_year = asset_2_per_wallet_start_year[asset]
            computed_data: ComputedData
            per_wallet_configuration = configuration.per_wallet_configuration
            if per_wallet_start_year is not None:
                if per_wallet_configuration is None:
                    raise RP2RuntimeError(f"Internal error: per-wallet application of {asset} without per-wallet configuration")
                # The unused basis allocation method of the asset comes from the configuration: compute_tax_per_wallet() reads it there.
                computed_data = compute_tax_per_wallet(
                    configuration=configuration,
                    accounting_engine=accounting_engine,
                    input_data=input_data,
                    per_wallet_start_year=per_wallet_start_year,
                )
            else:
                computed_data = compute_tax(configuration=configuration, accounting_engine=accounting_engine, input_data=input_data)
            LOGGER.debug("ComputedData object: %s", computed_data)

            asset_to_computed_data[asset] = computed_data

        # Run report generators (both country-specific and non-country-specific)
        _find_and_run_report_generators(
            configuration=configuration,
            package_paths=[REPORT_GENERATOR_PACKAGE, f"{REPORT_GENERATOR_PACKAGE}.{country.country_iso_code}"],
            args=args,
            country=country,
            years_2_accounting_method_names=years_2_accounting_method_names,
            asset_to_computed_data=asset_to_computed_data,
            from_date=configuration.from_date,
            to_date=configuration.to_date,
        )
    except Exception:  # pylint: disable=broad-except
        LOGGER.exception("Fatal exception occurred:")
        sys.exit(1)

    LOGGER.info("Log file: %s", LOG_FILE)
    LOGGER.info("Generated output directory: %s", args.output_dir)
    LOGGER.info("Done")


# Logs the tax time zone (see Configuration.tax_timezone) and where its data comes from or, if there is none, that the date of each
# transaction is the date of its timestamp, with the country's warning, if any (R06 of the second review of eprbell/rp2#155). Example:
# "Tax time zone: America/New_York (time zone data: system time zone database in /usr/share/zoneinfo, version 2025b)".
def _log_tax_timezone(configuration: Configuration, country: AbstractCountry) -> None:
    tax_timezone = configuration.tax_timezone
    if tax_timezone is not None:
        LOGGER.info("Tax time zone: %s (time zone data: %s)", tax_timezone.key, get_timezone_data_source(tax_timezone.key))
        return
    LOGGER.info("Tax time zone: none (the date of each transaction is the date of its timestamp, in the time zone of the timestamp)")
    warning = country.get_missing_tax_timezone_warning()
    if warning:
        LOGGER.warning("%s", warning)


# First year of per-wallet application of an asset, or None if all its years use universal application. The application mode of each year
# of the report (see _get_report_years()) comes from the country's policy and the user's choice (application_mode in the country section, if
# any): a choice that a year doesn't allow is an error. Per-wallet application needs the per-wallet settings of the country section (at
# least the timezone): if they are missing it's an error, never a silent fallback to universal application.
def _get_per_wallet_start_year(configuration: Configuration, country: AbstractCountry, input_data: InputData, report_end_date: date) -> Optional[int]:
    policy = country.get_application_policy()
    try:
        year_2_mode = policy.get_year_2_mode(_get_report_years(configuration, input_data, report_end_date), configuration.application_mode)
        result = policy.get_per_wallet_start_year(year_2_mode)
    except RP2ValueError as exc:
        raise RP2ValueError(f"{input_data.asset}: {exc}") from exc
    if result is None:
        return None
    if configuration.per_wallet_configuration is None:
        raise RP2ValueError(
            f"{input_data.asset} has transactions or holdings in {result} or later (the report ends on {report_end_date}), when "
            f"{country.country_iso_code.upper()} requires per-wallet application: add a 'country.{country.country_iso_code}' section with at least "
            f"the 'timezone' field to the configuration file (see docs/input_files.md), or end the report before {result} with -t"
        )
    LOGGER.info(
        "%s: universal application before %d, per-wallet application from %d (timezone %s)",
        input_data.asset,
        result,
        result,
        configuration.per_wallet_configuration.timezone_name,
    )
    return result


# Loads an accounting method plugin by name (e.g. "fifo"), exiting with an error if it doesn't exist.
def _load_accounting_method(accounting_method_name: str) -> AbstractAccountingMethod:
    try:
        return load_accounting_method(accounting_method_name)
    except (RP2TypeError, RP2ValueError) as exc:
        LOGGER.error("%s", exc)
        sys.exit(1)


# A transaction that takes coins from lots needs the accounting method of its tax year, to select the lots (each year uses the method of the
# latest entry of the accounting_methods section at or before it, see get_accounting_method_years()). These are:
# - in universal application, the taxable events (see AbstractTransaction.is_taxable()): sales and other disposals (e.g. fees), and
#   transfers with a fee, which is a disposal. A transfer without a fee takes no coins from lots, so it needs no method;
# - in per-wallet application (from per_wallet_start_year, the first per-wallet year of the asset, if any), also every transfer, which moves
#   lots from one wallet to the other.
# Checked before any computation, so that a configuration whose first entry comes after such a transaction is reported clearly: e.g.
# "2025 = fifo" with a sale in 2020 used to stop during the computation with "Internal error: no accounting method assigned for year 2020".
# Purchases and income don't take coins from lots, so they can be in earlier years, and so can transfers without a fee in universal years:
# e.g. with "2021 = fifo", a transfer without a fee in 2020 and a sale in 2021 work, as in RP2 1.7.2. Before (C03 of the third review of
# eprbell/rp2#155), every transfer before the first entry was rejected.
def _check_accounting_method_years(
    years_2_accounting_method_names: Dict[int, str], asset_2_input_data: Dict[str, InputData], asset_2_per_wallet_start_year: Dict[str, Optional[int]]
) -> None:
    first_year = min(years_2_accounting_method_names)
    for asset, input_data in asset_2_input_data.items():
        per_wallet_start_year = asset_2_per_wallet_start_year[asset]
        for transaction_set in (input_data.unfiltered_out_transaction_set, input_data.unfiltered_intra_transaction_set):
            for transaction in transaction_set:
                if not isinstance(transaction, AbstractTransaction) or transaction.tax_year >= first_year:
                    continue
                is_per_wallet = per_wallet_start_year is not None and transaction.tax_year >= per_wallet_start_year
                if not is_per_wallet and not transaction.is_taxable():
                    continue
                # Why a transfer needs a method: e.g. "(row 11), whose fee is a disposal, is in tax year 2020".
                reason = ""
                if isinstance(transaction, IntraTransaction):
                    reason = (
                        f", which moves lots between wallets in per-wallet application (from {per_wallet_start_year}),"
                        if is_per_wallet
                        else ", whose fee is a disposal,"
                    )
                raise RP2ValueError(
                    f"{asset}: the {type(transaction).__name__} of {transaction.timestamp} (row {transaction.row}){reason} is in tax year "
                    f"{transaction.tax_year}, which has no accounting method: the accounting_methods section of the configuration file starts "
                    f"in {first_year} (add an entry for {transaction.tax_year} or earlier)"
                )


# Last day of the report: the -t date, if given, otherwise the tax date (see Configuration.tax_timezone) of the last transaction in the input
# (of all the assets being processed). It decides which years the report reaches, and so their application mode. It never depends on the
# current date: e.g. without -t, an input that ends in 2024 gives a report that ends in 2024, whenever RP2 runs.
def _get_report_end_date(configuration: Configuration, asset_2_input_data: Dict[str, InputData]) -> date:
    if configuration.to_date < MAX_DATE:
        return configuration.to_date
    return max((transaction.tax_date for input_data in asset_2_input_data.values() for transaction in _get_transactions(input_data)), default=MIN_DATE)


# Where the end of the report comes from, for the log: e.g. "the last transaction of B1, the asset selected with -a".
def _describe_report_end(configuration: Configuration, selected_asset: Optional[str]) -> str:
    if configuration.to_date < MAX_DATE:
        return "the -t date"
    if selected_asset:
        return f"the last transaction of {selected_asset}, the asset selected with -a"
    return "the last transaction of the input"


# With -a and without -t, the report ends on the date of the last transaction of the selected asset (see _get_report_end_date()), so it can
# end earlier than a report of all the assets. If it ends before the first year of per-wallet application of the country (the switch) while
# the asset still holds units, a report of all the assets (or one with -t) could reach the switch and assign these units to the wallets that
# hold them, while this report uses universal application only: the user is warned. The review of eprbell/rp2#155 (R10) decided to keep
# this behavior of -a. Example (US): the last transaction of B1 is in June 2024 and B2 has transactions in 2025. rp2_us -a B1 ends in June
# 2024 and uses universal application, while a report of both assets assigns the units of B1 to the wallets that hold them on January 1st,
# 2025. The units are compared with RP2's precision (13 decimals), like in the computation and the allocation at the switch: e.g. 0.00000000001
# B1 bought for $10 are units still held.
def _warn_if_report_ends_before_the_switch(configuration: Configuration, country: AbstractCountry, input_data: InputData, report_end_date: date) -> None:
    if configuration.to_date < MAX_DATE:
        return
    switch_years = sorted(
        period.start_year
        for period in country.get_application_policy().periods
        if ApplicationMode.PER_WALLET in period.allowed_modes and period.start_year > report_end_date.year
    )
    if not switch_years:
        return
    balance = RP2Decimal(sum((balance.final_balance for balance in BalanceSet(configuration, input_data, report_end_date)), ZERO))
    if balance <= ZERO:
        return
    switch = date(switch_years[0], 1, 1)
    LOGGER.warning(
        "%s: the report ends on %s, the date of the last transaction of %s (with -a and without -t), before per-wallet application starts "
        "on %s, and %s %s are still held then: this report uses universal application only. A report of all the assets, or one with -t on %s "
        "or later, can reach the switch and assign these units to the wallets that hold them",
        input_data.asset,
        report_end_date,
        input_data.asset,
        switch,
        f"{balance.normalize():f}",
        input_data.asset,
        switch,
    )


# Tax years of the report in which the asset needs an application mode: the years of its transactions up to the end of the report and, if
# it still holds units at the end of the report, the year of the end of the report. Example (US): a coin bought in 2024 and never sold or
# moved, in a report that ends in 2025, needs per-wallet application from 2025, so that its unsold units are allocated to the wallets that
# hold them at the switch (Rev. Proc. 2024-28), even if it has no transactions in 2025. Its transactions after the end of the report don't
# matter: a report that ends in 2024 uses universal application only, and doesn't need the per-wallet settings. The balance is compared with
# RP2's precision (13 decimals), like in the allocation at the switch: e.g. 0.00000000001 coins bought for $10 in 2024 are allocated at the
# switch by a report that ends in 2025, like by one that ends in 2026 (before, the 10 decimals used here counted them as nothing).
def _get_report_years(configuration: Configuration, input_data: InputData, report_end_date: date) -> Set[int]:
    result = {transaction.tax_year for transaction in _get_transactions(input_data) if transaction.tax_date <= report_end_date}
    # The balance is only needed if the asset has no transactions in the last year of the report (and some before it).
    if result and report_end_date.year not in result:
        balance = RP2Decimal(sum((balance.final_balance for balance in BalanceSet(configuration, input_data, report_end_date)), ZERO))
        if balance > ZERO:
            result.add(report_end_date.year)
    return result


def _get_transactions(input_data: InputData) -> Iterator[AbstractTransaction]:
    for transaction_set in (input_data.unfiltered_in_transaction_set, input_data.unfiltered_out_transaction_set, input_data.unfiltered_intra_transaction_set):
        for transaction in transaction_set:
            if isinstance(transaction, AbstractTransaction):
                yield transaction


def _find_and_run_report_generators(
    configuration: Configuration,
    package_paths: List[str],
    args: Namespace,
    country: AbstractCountry,
    years_2_accounting_method_names: Dict[int, str],
    asset_to_computed_data: Dict[str, ComputedData],
    from_date: date,
    to_date: date,
) -> None:
    generators = configuration.generators.copy()
    # The reports are written in a staging directory, and moved into the output directory only when all of them are written (see
    # StagedOutput).
    staged_output: StagedOutput = StagedOutput(Path(args.output_dir))
    LOGGER.info("Writing the reports in %s: they are moved into %s when all of them are written", staged_output.staging_dir.resolve(), args.output_dir)
    kept_file_names: List[str] = []
    try:
        _run_report_generators(
            generators=generators,
            package_paths=package_paths,
            args=args,
            country=country,
            years_2_accounting_method_names=years_2_accounting_method_names,
            asset_to_computed_data=asset_to_computed_data,
            staging_dir=staged_output.staging_dir,
            kept_file_names=kept_file_names,
            from_date=from_date,
            to_date=to_date,
        )
        if generators:
            LOGGER.error("Report generator plugins %s not found. Exiting...", ", ".join(generators))
            sys.exit(1)
        staged_output.publish(kept_file_names)
    except BaseException:
        # Including the exit above, and Ctrl-C.
        staged_output.discard()
        raise


# Runs the generators of the given names that are in the given packages, removing from generators the names it finds. They write their
# reports in staging_dir, and the names of their files that must be kept are added to kept_file_names (see StagedOutput). The generators
# that don't run keep no file, and their reports in the output directory stay as they are: e.g. after a run of all the reports, a run with
# generators = open_positions replaces only the Open Positions report, and leaves the opening allocation report of the earlier run with
# its name.
def _run_report_generators(
    generators: Set[str],
    package_paths: List[str],
    args: Namespace,
    country: AbstractCountry,
    years_2_accounting_method_names: Dict[int, str],
    asset_to_computed_data: Dict[str, ComputedData],
    staging_dir: Path,
    kept_file_names: List[str],
    from_date: date,
    to_date: date,
) -> None:
    for package_path in package_paths:
        # Load report generator plugins and call their generate() method
        try:
            package: ModuleType = import_module(package_path)
        except ModuleNotFoundError:
            # Path not found
            continue
        plugin_name: str
        is_package: bool
        for *_, plugin_name, is_package in iter_modules(package.__path__, package.__name__ + "."):
            if is_package:
                continue
            if plugin_name not in generators:
                continue
            generators.remove(plugin_name)
            output_module: ModuleType = import_module(plugin_name, package=REPORT_GENERATOR_PACKAGE)
            if hasattr(output_module, "Generator"):
                generator: AbstractReportGenerator = output_module.Generator()
                LOGGER.debug("Generator object: '%s'", generator)
                LOGGER.info("Generating output for plugin '%s'", plugin_name)
                if not hasattr(generator, "generate"):
                    LOGGER.error("Plugin '%s' has no 'generate' method. Exiting...", plugin_name)
                    sys.exit(1)
                generator.generate(
                    country=country,
                    years_2_accounting_method_names=years_2_accounting_method_names,
                    asset_to_computed_data=asset_to_computed_data,
                    output_dir_path=str(staging_dir),
                    output_file_prefix=args.prefix,
                    from_date=from_date,
                    to_date=to_date,
                    generation_language=args.generation_language,
                )
                # A generator that doesn't derive from AbstractReportGenerator keeps no file.
                if hasattr(generator, "get_kept_output_file_paths"):
                    kept_paths: List[Path] = generator.get_kept_output_file_paths(years_2_accounting_method_names, args.output_dir, args.prefix)
                    kept_file_names.extend(path.name for path in kept_paths)


def _validate_accounting_methods(country: AbstractCountry) -> List[str]:
    # Load accounting method plugins
    package: ModuleType = import_module(ACCOUNTING_METHOD_PACKAGE)
    plugin_name: str
    is_package: bool
    result: List[str] = []
    accounting_methods: Set[str] = country.get_accounting_methods()

    if not country.get_default_accounting_method():
        LOGGER.error("No default accounting method defined in the country plugin. Exiting...")
        sys.exit(1)

    if not country.get_accounting_methods():
        LOGGER.error("No accounting methods defined in the country plugin. Exiting...")
        sys.exit(1)

    for *_, plugin_name, is_package in iter_modules(package.__path__, package.__name__ + "."):
        if is_package:
            continue
        normalized_plugin_name = plugin_name.rsplit(".", 1)[1]
        if normalized_plugin_name in accounting_methods:
            result.append(normalized_plugin_name)

    if not result:
        LOGGER.error("No accounting method plugins found. Exiting...")
        sys.exit(1)

    return sorted(result)


def _setup_argument_parser(country: AbstractCountry) -> ArgumentParser:
    accounting_methods = _validate_accounting_methods(country)
    # Per-wallet application and its time zone (the timezone field of the country section) exist only in countries whose policy allows
    # per-wallet application (e.g. the US): the help of the other countries doesn't mention them.
    allows_per_wallet = country.get_application_policy().allows_per_wallet
    time_zone_help = ", in the time zone of the country section of\nthe configuration file, if it has one" if allows_per_wallet else ""

    parser: ArgumentParser = ArgumentParser(
        description=(
            "Generate capital gain/loss report and balances for crypto holdings. Links:\n"
            "- documentation: https://github.com/eprbell/rp2/blob/main/README.md\n"
            "- FAQ: https://github.com/eprbell/rp2/blob/main/docs/user_faq.md\n"
            "- support RP2 by leaving a star on Github: https://github.com/eprbell/rp2"
        ),
        formatter_class=RawTextHelpFormatter,
    )

    parser.add_argument(
        "-a",
        "--asset",
        action="store",
        help="Generate report only for the given ASSET",
        metavar="ASSET",
        type=str,
    )
    parser.add_argument(
        "-f",
        "--from_date",
        action="store",
        default=MIN_DATE,
        help=f"Generate report from the given date (in ISO 8601 format: e.g. YYYY-MM-DD){time_zone_help}",
        metavar="DATE",
        type=date.fromisoformat,
    )
    parser.add_argument(
        "-g",
        "--generation-language",
        action="store",
        default=country.get_default_generation_language(),
        help="Language to use during generation (in ISO 639-1 format)",
        metavar="GENERATION_LANGUAGE",
        type=str,
    )
    parser.add_argument(
        "-l",
        "--plugin",
        action="store",
        help=SUPPRESS,
        metavar="PLUGIN",
        type=str,
    )
    parser.add_argument(
        "-m",
        "--method",
        default="",
        choices=accounting_methods,
        help=f"accounting method (default: '{country.get_default_accounting_method()}'; alternatively use the 'accounting_methods' section of\n"
        "the configuration file to change it by year)."
        + (" In per-wallet application it applies to both sales and transfers." if allows_per_wallet else "")
        + f"\nSupported values: {', '.join(accounting_methods)}",
        metavar="METHOD",
        type=str,
    )
    parser.add_argument(
        "-n",
        "--allow_negative_balances",
        action="store_true",
        help="allow exchange balances to be negative (default: '%(default)s')."
        + (" Not applied to the years with per-wallet application:\nthere a wallet can't sell or send more than it holds." if allows_per_wallet else ""),
    )
    parser.add_argument(
        "-o",
        "--output_dir",
        action="store",
        default="output/",
        help="Write output to OUTPUT_DIR  (default: '%(default)s')",
        metavar="OUTPUT_DIR",
        type=str,
    )
    parser.add_argument(
        "-p",
        "--prefix",
        action="store",
        default="",
        help="Prepend output file names with PREFIX (it can't contain /, \\ or :, use -o for the output directory)",
        metavar="PREFIX",
        type=str,
    )
    parser.add_argument(
        "-t",
        "--to_date",
        action="store",
        default=MAX_DATE,
        help=f"Generate report up to the given date (in ISO 8601 format: e.g. YYYY-MM-DD){time_zone_help}.\n"
        "Without this option the report ends on the date of its last transaction."
        + ("\nThe end of the report decides whether it needs per-wallet application." if allows_per_wallet else ""),
        metavar="DATE",
        type=date.fromisoformat,
    )
    parser.add_argument(
        "-v",
        "--version",
        action="version",
        version=f"RP2 {_VERSION} (https://github.com/eprbell/rp2)",
        help="Print RP2 version",
    )
    parser.add_argument(
        "configuration_file",
        action="store",
        help="Configuration file",
        metavar="CONFIGURATION",
        type=str,
    )
    parser.add_argument(
        "input_file",
        action="store",
        help="ODS file containing input transactions",
        metavar="INPUT",
        type=str,
    )

    return parser


def _setup_paths(parser: ArgumentParser, configuration_file: str, input_file: str, output_dir: str) -> None:
    if not Path(configuration_file).exists():
        print(f"Configuration file '{configuration_file}' not found")
        parser.print_help()
        sys.exit(1)

    if not input_file.endswith(".ods"):
        print(f"Input file '{input_file}' does not end with '.ods'")
        parser.print_help()
        sys.exit(1)

    if not Path(input_file).exists():
        print(f"Input file '{input_file}' not found")
        parser.print_help()
        sys.exit(1)

    output_dir_path: Path = Path(output_dir)
    if not output_dir_path.exists():
        output_dir_path.mkdir(parents=True)
    if not output_dir_path.is_dir():
        print(f"output_dir '{output_dir}' exists but it's not a directory")
        parser.print_help()
        sys.exit(1)
