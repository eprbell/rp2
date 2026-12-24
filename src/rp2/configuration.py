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

import json
from configparser import ConfigParser, SectionProxy
from datetime import date, datetime
from enum import Enum
from importlib import import_module
from pathlib import Path
from pkgutil import iter_modules
from threading import Lock
from typing import Any, Dict, List, Optional, Set, Tuple
from zoneinfo import ZoneInfo

from jsonschema import validate

from rp2.abstract_country import AbstractCountry, check_country_methods
from rp2.account import Account
from rp2.application_policy import ApplicationMode
from rp2.configuration_schema import CONFIGURATION_SCHEMA
from rp2.per_wallet_configuration import PerWalletConfiguration
from rp2.rp2_decimal import ZERO, RP2Decimal
from rp2.rp2_error import RP2TypeError, RP2ValueError
from rp2.timestamp_parser import parse_timestamp

MIN_DATE: date = date(1970, 1, 1)
MAX_DATE: date = date(9999, 12, 31)

REPORT_GENERATOR_PACKAGE = "rp2.plugin.report"


class Keyword(Enum):
    ACCOUNTING_METHODS = "accounting_methods"
    APPLICATION_MODE = "application_mode"
    ASSET = "asset"
    ASSETS = "assets"
    COUNTRY = "country"
    CRYPTO_FEE = "crypto_fee"
    CRYPTO_IN = "crypto_in"
    CRYPTO_OUT_NO_FEE = "crypto_out_no_fee"
    CRYPTO_OUT_WITH_FEE = "crypto_out_with_fee"
    CRYPTO_RECEIVED = "crypto_received"
    CRYPTO_SENT = "crypto_sent"
    EXCHANGE = "exchange"
    EXCHANGES = "exchanges"
    EXCHANGE_OUT_ASSET = "exchange_out_asset"
    EXCHANGE_OUT_UNIQUE_ID = "exchange_out_unique_id"
    FIAT_FEE = "fiat_fee"
    FIAT_IN_NO_FEE = "fiat_in_no_fee"
    FIAT_IN_WITH_FEE = "fiat_in_with_fee"
    FIAT_OUT_NO_FEE = "fiat_out_no_fee"
    FROM_EXCHANGE = "from_exchange"
    FROM_HOLDER = "from_holder"
    GENERAL = "general"
    GENERATORS = "generators"
    HOLDER = "holder"
    HOLDERS = "holders"
    IN_HEADER = "in_header"
    INTRA_HEADER = "intra_header"
    NOTES = "notes"
    OUT_HEADER = "out_header"
    PER_WALLET = "per_wallet"
    SPOT_PRICE = "spot_price"
    TIMESTAMP = "timestamp"
    TIMEZONE = "timezone"
    TO_EXCHANGE = "to_exchange"
    TO_HOLDER = "to_holder"
    TRANSACTION_TYPE = "transaction_type"
    UNIQUE_ID = "unique_id"
    UNUSED_BASIS_ALLOCATION_METHOD = "unused_basis_allocation_method"
    UNUSED_BASIS_ALLOCATION_WALLET_ORDER = "unused_basis_allocation_wallet_order"
    WITHHOLDING = "withholding"


# Fields of the general section (generators is optional): another field is an error, so that a misspelled one (e.g. generatorz) isn't
# ignored.
_GENERAL_FIELDS: Set[str] = {
    Keyword.ASSETS.value,
    Keyword.EXCHANGES.value,
    Keyword.GENERATORS.value,
    Keyword.HOLDERS.value,
}

# Fields of the country section ([country.<country code>], e.g. [country.us]) that configure per-wallet application: they are only valid
# for countries whose application policy allows it.
_PER_WALLET_FIELDS: Set[str] = {
    Keyword.TIMEZONE.value,
    Keyword.UNUSED_BASIS_ALLOCATION_METHOD.value,
    Keyword.UNUSED_BASIS_ALLOCATION_WALLET_ORDER.value,
}
# Per-wallet fields that can be overridden for a single asset, as <field>.<asset> (e.g. unused_basis_allocation_wallet_order.BTC).
_PER_WALLET_PER_ASSET_FIELDS: Set[str] = {
    Keyword.UNUSED_BASIS_ALLOCATION_METHOD.value,
    Keyword.UNUSED_BASIS_ALLOCATION_WALLET_ORDER.value,
}


_HEADER_COLUMNS: Dict[str, Set[str]] = {
    Keyword.IN_HEADER.value: {
        Keyword.TIMESTAMP.value,
        Keyword.ASSET.value,
        Keyword.EXCHANGE.value,
        Keyword.HOLDER.value,
        Keyword.TRANSACTION_TYPE.value,
        Keyword.SPOT_PRICE.value,
        Keyword.CRYPTO_IN.value,
        Keyword.CRYPTO_FEE.value,
        Keyword.FIAT_IN_NO_FEE.value,
        Keyword.FIAT_IN_WITH_FEE.value,
        Keyword.FIAT_FEE.value,
        Keyword.UNIQUE_ID.value,
        Keyword.NOTES.value,
        Keyword.EXCHANGE_OUT_ASSET.value,
        Keyword.EXCHANGE_OUT_UNIQUE_ID.value,
        Keyword.WITHHOLDING.value,
    },
    Keyword.OUT_HEADER.value: {
        Keyword.TIMESTAMP.value,
        Keyword.ASSET.value,
        Keyword.EXCHANGE.value,
        Keyword.HOLDER.value,
        Keyword.TRANSACTION_TYPE.value,
        Keyword.SPOT_PRICE.value,
        Keyword.CRYPTO_OUT_NO_FEE.value,
        Keyword.CRYPTO_FEE.value,
        Keyword.CRYPTO_OUT_WITH_FEE.value,
        Keyword.FIAT_OUT_NO_FEE.value,
        Keyword.FIAT_FEE.value,
        Keyword.UNIQUE_ID.value,
        Keyword.NOTES.value,
        Keyword.EXCHANGE_OUT_ASSET.value,
        Keyword.EXCHANGE_OUT_UNIQUE_ID.value,
    },
    Keyword.INTRA_HEADER.value: {
        Keyword.TIMESTAMP.value,
        Keyword.ASSET.value,
        Keyword.FROM_EXCHANGE.value,
        Keyword.FROM_HOLDER.value,
        Keyword.TO_EXCHANGE.value,
        Keyword.TO_HOLDER.value,
        Keyword.SPOT_PRICE.value,
        Keyword.CRYPTO_SENT.value,
        Keyword.CRYPTO_RECEIVED.value,
        Keyword.UNIQUE_ID.value,
        Keyword.NOTES.value,
    },
}


class Configuration:  # pylint: disable=too-many-public-methods
    @classmethod
    def type_check(cls, name: str, instance: "Configuration") -> "Configuration":
        cls.type_check_parameter_name(name)
        if not isinstance(instance, cls):
            raise RP2TypeError(f"Parameter '{name}' is not of type {cls.__name__}: {instance}")
        return instance

    def __init__(  # pylint: disable=too-many-branches
        self,
        configuration_path: str,
        country: AbstractCountry,
        from_date: date = MIN_DATE,
        to_date: date = MAX_DATE,
        allow_negative_balances: bool = False,
    ) -> None:
        self.__configuration_path: str = self.type_check_string("configuration_path", configuration_path)
        self.__country = AbstractCountry.type_check("country", country)
        # The methods of the country plugin are checked before they're used (see check_country_methods()), also when RP2 is used as a library.
        check_country_methods(country)
        if not isinstance(from_date, date):
            raise RP2TypeError("Parameter 'from_date' is not of type date")
        self.__from_date: date = from_date
        if not isinstance(to_date, date):
            raise RP2TypeError("Parameter 'to_date' is not of type date")
        self.__to_date: date = to_date
        if self.__from_date > self.__to_date:
            raise RP2ValueError("Parameter from_date cannot be greater than to_date")
        self.__allow_negative_balances = self.type_check_bool("allow_negative_balances", allow_negative_balances)

        self.__in_header: Dict[str, int] = {}
        self.__out_header: Dict[str, int] = {}
        self.__intra_header: Dict[str, int] = {}
        self.__assets: Set[str] = set()
        self.__exchanges: Set[str] = set()
        self.__holders: Set[str] = set()
        self.__generators: Set[str] = {f"{REPORT_GENERATOR_PACKAGE}.{generator}" for generator in country.get_report_generators()}
        self.__years_2_accounting_method_names: Dict[int, str] = {}
        self.__country_section: Optional[SectionProxy] = None
        self.__application_mode: Optional[ApplicationMode] = None
        self.__per_wallet_configuration: Optional[PerWalletConfiguration] = None
        self.__tax_timezone: Optional[ZoneInfo] = None
        self.__artificial_id_counter: int = 0
        self.__lock = Lock()

        if not Path(configuration_path).exists():
            raise RP2ValueError(f"Error: {configuration_path} does not exist")

        with open(configuration_path, encoding="utf-8") as configuration_file:
            try:
                # JSON configuration is deprecated: if JSON is detected, raise an exception
                json_configuration: Any = json.load(configuration_file)
                validate(instance=json_configuration, schema=CONFIGURATION_SCHEMA)
                raise RP2ValueError(
                    "Configuration file uses the deprecated JSON-format, instead of the INI format. "
                    f"To convert the JSON configuration to INI use: rp2_config {configuration_path}"
                )
            except json.JSONDecodeError:
                pass

            ini_configuration: ConfigParser = ConfigParser()
            ini_configuration.read(configuration_path)

            for section_name in ini_configuration.sections():
                section_name = section_name.strip()
                normalized_section_name: str = section_name.split(" ", 1)[0].strip()
                if normalized_section_name == Keyword.GENERAL.value:
                    if self.__assets or self.__exchanges or self.__holders:
                        raise RP2ValueError(f"{configuration_path}: section '{normalized_section_name}' found multiple times in configuration file")
                    for field_name in ini_configuration[section_name]:
                        if field_name not in _GENERAL_FIELDS:
                            raise RP2ValueError(
                                f"{configuration_path}: invalid field '{field_name}' in section '{section_name}' (its fields are: "
                                f"{', '.join(sorted(_GENERAL_FIELDS))})"
                            )
                    self.__assets = self._validate_string_set(Keyword.ASSETS.value, ini_configuration[section_name], configuration_path)
                    self.__exchanges = self._validate_string_set(Keyword.EXCHANGES.value, ini_configuration[section_name], configuration_path)
                    self.__holders = self._validate_string_set(Keyword.HOLDERS.value, ini_configuration[section_name], configuration_path)
                    if Keyword.GENERATORS.value in ini_configuration[section_name]:
                        self.__generators = self._get_generator_modules(
                            self._validate_string_set(Keyword.GENERATORS.value, ini_configuration[section_name], configuration_path), configuration_path
                        )
                elif normalized_section_name == Keyword.IN_HEADER.value:
                    if self.__in_header:
                        raise RP2ValueError(f"{configuration_path}: section '{normalized_section_name}' found multiple times in configuration file")
                    self.__in_header = self._validate_header_section(ini_configuration[section_name], normalized_section_name, configuration_path)
                elif normalized_section_name == Keyword.OUT_HEADER.value:
                    if self.__out_header:
                        raise RP2ValueError(f"{configuration_path}: section '{normalized_section_name}' found multiple times in configuration file")
                    self.__out_header = self._validate_header_section(ini_configuration[section_name], normalized_section_name, configuration_path)
                elif normalized_section_name == Keyword.INTRA_HEADER.value:
                    if self.__intra_header:
                        raise RP2ValueError(f"{configuration_path}: section '{normalized_section_name}' found multiple times in configuration file")
                    self.__intra_header = self._validate_header_section(ini_configuration[section_name], normalized_section_name, configuration_path)
                elif normalized_section_name == Keyword.ACCOUNTING_METHODS.value:
                    if self.__years_2_accounting_method_names:
                        raise RP2ValueError(f"{configuration_path}: section '{normalized_section_name}' found multiple times in configuration file")
                    self.__years_2_accounting_method_names = self._validate_accounting_method_section(ini_configuration[section_name], configuration_path)
                elif normalized_section_name == Keyword.PER_WALLET.value:
                    raise RP2ValueError(
                        f"{configuration_path}: section '{normalized_section_name}' has been replaced by '{self._country_section_name()}' "
                        "(see docs/input_files.md)"
                    )
                elif normalized_section_name.partition(".")[0] == Keyword.COUNTRY.value:
                    if normalized_section_name.lower() != self._country_section_name():
                        raise RP2ValueError(
                            f"{configuration_path}: section '{normalized_section_name}' is for another country: this is rp2_"
                            f"{country.country_iso_code}, whose section is '{self._country_section_name()}'"
                        )
                    if self.__country_section is not None:
                        raise RP2ValueError(f"{configuration_path}: section '{normalized_section_name}' found multiple times in configuration file")
                    self.__country_section = ini_configuration[section_name]
                else:
                    raise RP2ValueError(f"{configuration_path}: invalid section '{section_name}' found")

        if not self.__assets:
            raise RP2ValueError(f"{configuration_path}: no '{Keyword.ASSETS.value}' field defined in {Keyword.GENERAL.value} section")
        if not self.__exchanges:
            raise RP2ValueError(f"{configuration_path}: no '{Keyword.EXCHANGES.value}' field defined in {Keyword.GENERAL.value} section")
        if not self.__holders:
            raise RP2ValueError(f"{configuration_path}: no '{Keyword.HOLDERS.value}' field defined in {Keyword.GENERAL.value} section")
        if not self.__in_header:
            raise RP2ValueError(f"{configuration_path}: empty '{Keyword.IN_HEADER.value}' section")
        if not self.__out_header:
            raise RP2ValueError(f"{configuration_path}: empty '{Keyword.OUT_HEADER.value}' section")
        if not self.__intra_header:
            raise RP2ValueError(f"{configuration_path}: empty '{Keyword.INTRA_HEADER.value}' section")

        # The columns of linked exchanges (see linked_exchange.py) go together: the asset and the unique id of the sale, and the withholding
        # of an IN row, which needs them.
        for header_name, header in ((Keyword.IN_HEADER.value, self.__in_header), (Keyword.OUT_HEADER.value, self.__out_header)):
            if (Keyword.EXCHANGE_OUT_ASSET.value in header) != (Keyword.EXCHANGE_OUT_UNIQUE_ID.value in header):
                raise RP2ValueError(
                    f"{configuration_path}: section '{header_name}' must have both '{Keyword.EXCHANGE_OUT_ASSET.value}' and "
                    f"'{Keyword.EXCHANGE_OUT_UNIQUE_ID.value}' (the asset and the unique id of the sale of an exchange), or neither"
                )
        if Keyword.WITHHOLDING.value in self.__in_header and Keyword.EXCHANGE_OUT_ASSET.value not in self.__in_header:
            raise RP2ValueError(
                f"{configuration_path}: section '{Keyword.IN_HEADER.value}' has '{Keyword.WITHHOLDING.value}' without "
                f"'{Keyword.EXCHANGE_OUT_ASSET.value}' and '{Keyword.EXCHANGE_OUT_UNIQUE_ID.value}': a withholding needs the link to the sale of "
                "the exchange"
            )

        # The country section refers to assets, exchanges and holders, so it's validated after the general section.
        if self.__country_section is not None:
            self._validate_country_section(self.__country_section, configuration_path)

        # Used by __repr__()
        self.__sorted_assets: List[str] = sorted(self.__assets)
        self.__sorted_exchanges: List[str] = sorted(self.__exchanges)
        self.__sorted_holders: List[str] = sorted(self.__holders)

    def _validate_string_set(self, field_name: str, section: SectionProxy, configuration_path: str) -> Set[str]:
        if field_name not in section:
            raise RP2ValueError(f"{configuration_path}: section '{section.name}' doesn't contain mandatory field '{field_name}'")
        list_as_string = section[field_name]
        if not list_as_string or not list_as_string.strip():
            raise RP2ValueError(f"{configuration_path}: field '{field_name}' in section '{section.name}' cannot be empty")
        list_as_values: List[str] = [value.strip() for value in list_as_string.split(",")]
        if not list_as_values:
            raise RP2ValueError(f"{configuration_path}: field '{field_name}' in section '{section.name}' cannot be empty")
        result: Set[str] = set()
        for element in list_as_values:
            if not element:
                raise RP2ValueError(f"{configuration_path}: field '{field_name}' in section '{section.name}' cannot contain empty elements")
            if not isinstance(element, str):
                raise RP2ValueError(f"{configuration_path}: field '{field_name}' in section '{section.name}' cannot contain non-string elements")
            if element in result:
                raise RP2ValueError(f"{configuration_path}: field '{field_name}' in section '{section.name}' contains duplicate elements: {element}")
            result.add(element)
        return set(list_as_values)

    # The module names of the report generators of the generators field (the command line runs the generators of those modules). A
    # generator can be named by its module name (e.g. rp2.plugin.report.us.tax_report_us), by its name in the package of the report
    # generators, like the default generators of the country (e.g. us.tax_report_us or open_positions), or, for a generator of the country,
    # by the last part of that name (e.g. tax_report_us). Like the command line, only the generators of the package and of the country's
    # subpackage (e.g. rp2.plugin.report.us for rp2_us) can be used: another name is an error, which lists the available generators.
    def _get_generator_modules(self, generator_names: Set[str], configuration_path: str) -> Set[str]:
        name_2_module_name: Dict[str, str] = {}
        available_names: List[str] = []
        for package_name in (REPORT_GENERATOR_PACKAGE, f"{REPORT_GENERATOR_PACKAGE}.{self.__country.country_iso_code}"):
            try:
                package = import_module(package_name)
            except ModuleNotFoundError:
                # The country has no generators of its own.
                continue
            for *_, module_name, is_package in iter_modules(package.__path__, f"{package_name}."):
                # Modules without a Generator class (e.g. abstract_ods_generator) aren't generators.
                if is_package or not hasattr(import_module(module_name), "Generator"):
                    continue
                name: str = module_name[len(REPORT_GENERATOR_PACKAGE) + 1 :]
                available_names.append(name)
                name_2_module_name[module_name] = module_name
                name_2_module_name[name] = module_name
                # The generators of the package come first: a short name of the country can't take their names.
                name_2_module_name.setdefault(name.rsplit(".", 1)[-1], module_name)
        result: Set[str] = set()
        for generator_name in sorted(generator_names):
            if generator_name not in name_2_module_name:
                raise RP2ValueError(
                    f"{configuration_path}: unknown report generator '{generator_name}' in field '{Keyword.GENERATORS.value}' of section "
                    f"'{Keyword.GENERAL.value}' (available for rp2_{self.__country.country_iso_code}: {', '.join(sorted(available_names))})"
                )
            result.add(name_2_module_name[generator_name])
        return result

    def _validate_header_section(self, section: SectionProxy, normalized_section_name: str, configuration_path: str) -> Dict[str, int]:
        if not section:
            raise RP2ValueError(f"{configuration_path}: section '{section.name}' cannot be empty")
        header_2_column: Dict[str, int] = {}
        column_to_header: Dict[int, str] = {}
        for header, column in section.items():
            try:
                column_value: int = int(column.strip())
                if column_value < 0:
                    raise RP2ValueError(
                        f"{configuration_path}: invalid column value for field '{header}' in section '{section.name}' (positive integer was expected): {column}"
                    )
                if column_value in column_to_header:
                    raise RP2ValueError(
                        f"{configuration_path}: fields '{column_to_header[column_value]}' and "
                        f"'{header}' have the same value in section '{section.name}': {column_value}"
                    )
                if header not in _HEADER_COLUMNS[normalized_section_name]:
                    raise RP2ValueError(f"{configuration_path}: invalid column header in section '{section.name}': {header}")
                header_2_column[header.strip()] = column_value
                column_to_header[column_value] = header
            except ValueError as exc:
                raise RP2ValueError(
                    f"{configuration_path}: invalid column value for field '{header}' in section '{section.name}' (integer was expected): {column}"
                ) from exc
            except TypeError as exc:
                raise RP2ValueError(
                    f"{configuration_path}: invalid value type for field '{header}' in section '{section.name}' (integer was expected): {column}"
                ) from exc
        return header_2_column

    def _validate_accounting_method_section(self, section: SectionProxy, configuration_path: str) -> Dict[int, str]:
        if not section:
            raise RP2ValueError(f"{configuration_path}: section '{section.name}' cannot be empty")
        result: Dict[int, str] = {}
        for year, method in section.items():
            try:
                numeric_year: int = int(year.strip())
                if numeric_year < MIN_DATE.year:
                    raise RP2ValueError(
                        f"{configuration_path}: invalid year value in accounting method section (integer > {MIN_DATE.year} was expected): {year}"
                    )
                result[numeric_year] = method.strip()
            except ValueError as exc:
                raise RP2ValueError(f"{configuration_path}: invalid year value in accounting method section (integer was expected): {year}") from exc
            except TypeError as exc:
                raise RP2ValueError(f"{configuration_path}: invalid year type in accounting method section (integer was expected): {year}") from exc
        # The methods must be accounting methods of the country, like the one given with -m: e.g. Spain only accepts fifo, so "2024 = hifo" is
        # an error. Checked here, before any computation starts, so that a typo (e.g. "fifi") is reported at once.
        accounting_methods = self.__country.get_accounting_methods()
        for numeric_year, method in result.items():
            if method not in accounting_methods:
                raise RP2ValueError(
                    f"{configuration_path}: invalid accounting method '{method}' for {numeric_year} in section '{section.name}': valid values "
                    f"for country '{self.__country.country_iso_code}' are {', '.join(sorted(accounting_methods))}"
                )
        return result

    # Name of the section with the country-specific choices of this country (e.g. country.us).
    def _country_section_name(self) -> str:
        return f"{Keyword.COUNTRY.value}.{self.__country.country_iso_code.lower()}"

    # The country section has the user's choice of application mode (optional: the country's policy has a default for each year) and, for
    # countries whose policy allows per-wallet application, the per-wallet settings. Settings for per-wallet application are rejected for
    # countries that never use it, so that they can't be applied by accident.
    def _validate_country_section(self, section: SectionProxy, configuration_path: str) -> None:
        policy = self.__country.get_application_policy()
        if Keyword.APPLICATION_MODE.value in section:
            try:
                application_mode = ApplicationMode.from_string(section[Keyword.APPLICATION_MODE.value])
            except RP2ValueError as exc:
                raise RP2ValueError(f"{configuration_path}: section '{section.name}': {exc}") from exc
            if not any(application_mode in period.allowed_modes for period in policy.periods):
                raise RP2ValueError(
                    f"{configuration_path}: section '{section.name}': application mode '{application_mode.value}' is never allowed for country "
                    f"'{self.__country.country_iso_code}'"
                )
            self.__application_mode = application_mode
        per_wallet_field_names = [field_name for field_name in section if field_name != Keyword.APPLICATION_MODE.value]
        if not per_wallet_field_names:
            return
        if not policy.allows_per_wallet:
            raise RP2ValueError(
                f"{configuration_path}: invalid field '{per_wallet_field_names[0]}' in section '{section.name}': country "
                f"'{self.__country.country_iso_code}' always uses universal application"
            )
        # The allocation fields configure the rule of the switch, which the country's per-wallet rules apply (see AbstractPerWalletPolicy): a
        # country that doesn't define them can't use these fields (the time zone is still the one of its tax dates).
        if self.__country.get_per_wallet_policy() is None:
            allocation_field_names = [field_name for field_name in per_wallet_field_names if field_name.partition(".")[0] in _PER_WALLET_PER_ASSET_FIELDS]
            if allocation_field_names:
                raise RP2ValueError(
                    f"{configuration_path}: invalid field '{allocation_field_names[0]}' in section '{section.name}': country "
                    f"'{self.__country.country_iso_code}' doesn't define the rules of per-wallet application"
                )
        self.__per_wallet_configuration = self._validate_per_wallet_fields(section, configuration_path)
        # The time zone of the per-wallet settings is also the one of tax dates (see tax_timezone).
        self.__tax_timezone = self.__per_wallet_configuration.timezone

    def _validate_per_wallet_fields(self, section: SectionProxy, configuration_path: str) -> PerWalletConfiguration:
        asset_2_allocation_method: Dict[str, str] = {}
        asset_2_wallet_order: Dict[str, Tuple[Account, ...]] = {}
        for field_name, value in section.items():
            if field_name in _PER_WALLET_FIELDS or field_name == Keyword.APPLICATION_MODE.value:
                continue
            base_field_name, _, asset_name = field_name.partition(".")
            if base_field_name not in _PER_WALLET_PER_ASSET_FIELDS or not asset_name:
                raise RP2ValueError(f"{configuration_path}: invalid field '{field_name}' in section '{section.name}'")
            asset = self._get_asset_from_field_suffix(asset_name, field_name, section.name, configuration_path)
            if base_field_name == Keyword.UNUSED_BASIS_ALLOCATION_METHOD.value:
                asset_2_allocation_method[asset] = value.strip()
            else:
                asset_2_wallet_order[asset] = self._parse_wallet_order(value, section.name, configuration_path)
        if Keyword.TIMEZONE.value not in section:
            raise RP2ValueError(f"{configuration_path}: section '{section.name}' doesn't contain mandatory field '{Keyword.TIMEZONE.value}'")
        wallet_order: Tuple[Account, ...] = ()
        if Keyword.UNUSED_BASIS_ALLOCATION_WALLET_ORDER.value in section:
            wallet_order = self._parse_wallet_order(section[Keyword.UNUSED_BASIS_ALLOCATION_WALLET_ORDER.value], section.name, configuration_path)
        try:
            result = PerWalletConfiguration(
                timezone_name=section[Keyword.TIMEZONE.value].strip(),
                unused_basis_allocation_method=section.get(Keyword.UNUSED_BASIS_ALLOCATION_METHOD.value, "").strip() or None,
                unused_basis_allocation_wallet_order=wallet_order,
                asset_2_unused_basis_allocation_method=asset_2_allocation_method,
                asset_2_unused_basis_allocation_wallet_order=asset_2_wallet_order,
            )
        except RP2ValueError as exc:
            raise RP2ValueError(f"{configuration_path}: {exc}") from exc
        # Allocation methods must be accounting methods of the country (e.g. fifo, hifo or hifo_basis in the US): checked here, before any
        # computation starts, so that a typo (e.g. "fifi") is reported at once, even for an asset that is processed last.
        accounting_methods = self.__country.get_accounting_methods()
        for method_name in sorted(result.unused_basis_allocation_method_names):
            if method_name not in accounting_methods:
                raise RP2ValueError(
                    f"{configuration_path}: invalid unused basis allocation method '{method_name}' in section '{section.name}': valid values "
                    f"for country '{self.__country.country_iso_code}' are {', '.join(sorted(accounting_methods))}"
                )
        return result

    # The configuration parser lowercases field names, so the asset suffix of a per-asset field is matched case-insensitively.
    def _get_asset_from_field_suffix(self, asset_name: str, field_name: str, section_name: str, configuration_path: str) -> str:
        candidates = [asset for asset in self.__assets if asset.lower() == asset_name.lower()]
        if len(candidates) != 1:
            raise RP2ValueError(
                f"{configuration_path}: field '{field_name}' in section '{section_name}' refers to "
                f"{'an unknown' if not candidates else 'an ambiguous (differing only by case)'} asset '{asset_name}'"
            )
        return candidates[0]

    def _parse_wallet_order(self, value: str, section_name: str, configuration_path: str) -> Tuple[Account, ...]:
        return tuple(self._parse_account(wallet.strip(), section_name, configuration_path) for wallet in value.split(","))

    # Accounts are written as <exchange>/<holder> (e.g. Coinbase Pro/Bob): exchange and holder must be defined in the general section.
    def _parse_account(self, account_string: str, section_name: str, configuration_path: str) -> Account:
        candidates = [Account(exchange, holder) for exchange in self.__exchanges for holder in self.__holders if account_string == f"{exchange}/{holder}"]
        if len(candidates) != 1:
            raise RP2ValueError(
                f"{configuration_path}: invalid wallet '{account_string}' in section '{section_name}' (expected <exchange>/<holder>, using exchanges "
                "and holders from the general section)"
            )
        return candidates[0]

    def __repr__(self) -> str:
        return (
            f"Configuration(configuration_path={self.configuration_path}, "
            f"country={repr(self.country)}, "
            f"from_date={self.from_date if self.from_date > MIN_DATE else 'non-specified'}, "
            f"to_date={self.to_date if self.to_date < MAX_DATE else 'non-specified'}, "
            f"in_header={self.__in_header}, "
            f"out_header={self.__out_header}, "
            f"intra_header={self.__intra_header}, "
            f"assets={self.__sorted_assets}, "
            f"exchanges={self.__sorted_exchanges}, "
            f"holders={self.__sorted_holders})"
        )

    @property
    def configuration_path(self) -> str:
        return self.__configuration_path

    @property
    def country(self) -> AbstractCountry:
        return self.__country

    @property
    def from_date(self) -> date:
        return self.__from_date

    @property
    def to_date(self) -> date:
        return self.__to_date

    @property
    def allow_negative_balances(self) -> bool:
        return self.__allow_negative_balances

    @property
    def assets(self) -> Set[str]:
        return self.__assets

    # True if the input can link the two sides of an exchange (the exchange_out_asset and exchange_out_unique_id columns, see
    # linked_exchange.py): then the command line reads the sheets of all the assets, also with -a, to find the other side of each link.
    @property
    def has_exchange_links(self) -> bool:
        return Keyword.EXCHANGE_OUT_ASSET.value in self.__in_header or Keyword.EXCHANGE_OUT_ASSET.value in self.__out_header

    # The module names of the report generators to run: the default ones of the country, or those of the generators field of the general
    # section (e.g. rp2.plugin.report.open_positions).
    @property
    def generators(self) -> Set[str]:
        return self.__generators

    @property
    def years_2_accounting_method_names(self) -> Dict[int, str]:
        return self.__years_2_accounting_method_names

    @property
    def per_wallet_configuration(self) -> Optional[PerWalletConfiguration]:
        return self.__per_wallet_configuration

    # The user's choice of application mode (application_mode in the country section), or None to use the country's default for each year.
    @property
    def application_mode(self) -> Optional[ApplicationMode]:
        return self.__application_mode

    # Tax dates: the date and the year of a timestamp for tax purposes. RP2 uses them wherever a calendar date matters: date filters (-f and
    # -t), tax years and yearly totals, the accounting method of each year, the switch to per-wallet application and holding periods. The
    # timestamps don't change: reports show them as they are in the input, and transactions are still sorted by the instant they happen.
    # If the country section of the configuration file has a time zone (e.g. timezone = America/New_York in [country.us]), tax dates are
    # in that time zone, whatever the time zone of each timestamp. Example: 2025-12-31T23:30:00-08:00 (11:30 PM in Los Angeles) is 2:30 AM
    # of January 1st, 2026 in New York, so its tax date is 2026-01-01 and its tax year is 2026. Otherwise, as RP2 always did, the tax date of a
    # timestamp is the date in its own time zone (2025-12-31 in the example).
    @property
    def tax_timezone(self) -> Optional[ZoneInfo]:
        return self.__tax_timezone

    # The given timestamp in the tax time zone (the same instant), or the timestamp itself if there is no tax time zone (see tax_timezone).
    def get_tax_timestamp(self, timestamp: datetime) -> datetime:
        if not isinstance(timestamp, datetime) or timestamp.utcoffset() is None:
            raise RP2TypeError(f"Parameter 'timestamp' is not a timezone-aware datetime: {timestamp}")
        if self.__tax_timezone is None:
            return timestamp
        return timestamp.astimezone(self.__tax_timezone)

    def get_tax_date(self, timestamp: datetime) -> date:
        return self.get_tax_timestamp(timestamp).date()

    def get_tax_year(self, timestamp: datetime) -> int:
        return self.get_tax_timestamp(timestamp).year

    def __get_table_constructor_argument_pack(self, data: List[Any], table_type: str, header: Dict[str, int]) -> Dict[str, Any]:
        if not isinstance(data, List):
            raise RP2TypeError(f"Parameter 'data' value is not a List: {data}")
        max_column: int = header[max(header, key=header.get)]  # type: ignore
        if len(data) <= max_column:
            raise RP2ValueError(
                f"Parameter 'data' has length {len(data)}, but required minimum from {table_type}-table headers in "
                f"{self.__configuration_path} is {max_column + 1}: {data}"
            )
        pack: Dict[str, Any] = {argument: data[position] for argument, position in header.items()}

        return pack

    def get_in_table_constructor_argument_pack(self, data: List[Any]) -> Dict[str, Any]:
        return self.__get_table_constructor_argument_pack(data, "in", self.__in_header)

    def get_out_table_constructor_argument_pack(self, data: List[Any]) -> Dict[str, Any]:
        return self.__get_table_constructor_argument_pack(data, "out", self.__out_header)

    def get_intra_table_constructor_argument_pack(self, data: List[Any]) -> Dict[str, Any]:
        return self.__get_table_constructor_argument_pack(data, "intra", self.__intra_header)

    def get_in_table_column_position(self, input_parameter: str) -> int:
        self.type_check_string("input_parameter", input_parameter)
        if input_parameter not in self.__in_header:
            raise RP2ValueError(f"Unknown 'input_parameter' {input_parameter}")
        return self.__in_header[input_parameter]

    def get_out_table_column_position(self, input_parameter: str) -> int:
        self.type_check_string("input_parameter", input_parameter)
        if input_parameter not in self.__out_header:
            raise RP2ValueError(f"Unknown 'input_parameter' {input_parameter}")
        return self.__out_header[input_parameter]

    def get_intra_table_column_position(self, input_parameter: str) -> int:
        self.type_check_string("input_parameter", input_parameter)
        if input_parameter not in self.__intra_header:
            raise RP2ValueError(f"Unknown 'input_parameter' {input_parameter}")
        return self.__intra_header[input_parameter]

    @classmethod
    def type_check_internal_id(cls, name: str, value: int) -> int:
        return cls.type_check_int(name, value)

    @classmethod
    # The instant of a timestamp of the input: the same text gives the same instant on every computer and on every day (see
    # timestamp_parser.py for the accepted formats). Example: 2020-01-21 11:15:00+00:00.
    def type_check_timestamp_from_string(cls, name: str, value: str) -> datetime:
        cls.type_check_string(name, value)
        return parse_timestamp(name, value)

    def type_check_exchange(self, name: str, value: str) -> str:
        self.type_check_string(name, value)
        if value not in self.__exchanges:
            raise RP2ValueError(f"Parameter '{name}' value is not known: {value}")
        return value

    def type_check_holder(self, name: str, value: str) -> str:
        self.type_check_string(name, value)
        if value not in self.__holders:
            raise RP2ValueError(f"Parameter '{name}' value is not known: {value}")
        return value

    def type_check_asset(self, name: str, value: str) -> str:
        self.type_check_string(name, value)
        if value not in self.__assets:
            raise RP2ValueError(f"Parameter '{name}' value is not known: {value}")
        return value

    @classmethod
    def type_check_parameter_name(cls, name: str) -> str:
        if not isinstance(name, str):
            raise RP2TypeError(f"Parameter name is not a string: {name}")
        return name

    @classmethod
    def type_check_string_or_integer(cls, name: str, value: str) -> str:
        cls.type_check_parameter_name(name)
        if not isinstance(value, (str, int, float)):
            raise RP2TypeError(f"Parameter '{name}' has non-string value {repr(value)}")
        return str(value)

    @classmethod
    def type_check_string(cls, name: str, value: str) -> str:
        cls.type_check_parameter_name(name)
        if not isinstance(value, str):
            raise RP2TypeError(f"Parameter '{name}' has non-string value {repr(value)}")
        return value

    @classmethod
    def type_check_positive_int(cls, name: str, value: int, non_zero: bool = False) -> int:
        result: int = cls.type_check_int(name, value)
        if result < 0:
            raise RP2ValueError(f"Parameter '{name}' has non-positive value {value}")
        if non_zero and result == 0:
            raise RP2ValueError(f"Parameter '{name}' has zero value")
        return result

    @classmethod
    def type_check_int(cls, name: str, value: int) -> int:
        cls.type_check_parameter_name(name)
        if not isinstance(value, int):
            raise RP2TypeError(f"Parameter '{name}' has non-integer value {repr(value)}")
        return value

    @classmethod
    def type_check_positive_float(cls, name: str, value: float, non_zero: bool = False) -> float:
        result: float = cls.type_check_float(name, value)
        if result < 0:
            raise RP2ValueError(f"Parameter '{name}' has non-positive value {value}")
        if non_zero and result == 0:
            raise RP2ValueError(f"Parameter '{name}' has zero value")
        return result

    @classmethod
    def type_check_float(cls, name: str, value: float) -> float:
        cls.type_check_parameter_name(name)
        if not isinstance(value, (int, float)):
            raise RP2TypeError(f"Parameter '{name}' has non-numeric value {repr(value)}")
        return value

    @classmethod
    def type_check_bool(cls, name: str, value: bool) -> bool:
        cls.type_check_parameter_name(name)
        if not isinstance(value, bool):
            raise RP2TypeError(f"Parameter '{name}' has non-bool value {repr(value)}")
        return value

    @classmethod
    def type_check_positive_decimal(cls, name: str, value: RP2Decimal, non_zero: bool = False) -> RP2Decimal:
        result: RP2Decimal = cls.type_check_decimal(name, value)
        if result < ZERO:
            raise RP2ValueError(f"Parameter '{name}' has non-positive value {value}")
        if non_zero and result == ZERO:
            raise RP2ValueError(f"Parameter '{name}' has zero value")
        return result

    @classmethod
    def type_check_decimal(cls, name: str, value: RP2Decimal) -> RP2Decimal:
        cls.type_check_parameter_name(name)
        if not isinstance(value, RP2Decimal):
            raise RP2TypeError(f"Parameter '{name}' has non-RP2Decimal value {repr(value)}")
        return value

    def get_new_artificial_id(self) -> int:
        result: int
        with self.__lock:
            self.__artificial_id_counter -= 1
            result = self.__artificial_id_counter
        return result
