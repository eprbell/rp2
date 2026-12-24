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

import os
import re
import subprocess
import sys
import unittest
from configparser import ConfigParser
from datetime import datetime, timedelta, timezone
from tempfile import NamedTemporaryFile, TemporaryDirectory
from typing import Dict, Optional, Set

from computer_time_zones import CHINA_TIME, US_CENTRAL_TIME, US_PACIFIC_TIME, UTC, can_set_computer_time_zone, computer_set_to
from dateutil.tz import tzoffset, tzutc

from rp2.abstract_country import AbstractCountry
from rp2.account import Account
from rp2.application_policy import ApplicationMode
from rp2.configuration import Configuration, Keyword
from rp2.plugin.country.es import ES
from rp2.plugin.country.ie import IE
from rp2.plugin.country.jp import JP
from rp2.plugin.country.us import US
from rp2.rp2_decimal import ZERO, RP2Decimal
from rp2.rp2_error import RP2TypeError, RP2ValueError


class TestConfiguration(unittest.TestCase):  # pylint: disable=too-many-public-methods
    _country: AbstractCountry
    _configuration: Configuration

    @classmethod
    def setUpClass(cls) -> None:
        TestConfiguration._country = US()
        TestConfiguration._configuration = Configuration("./config/test_data.ini", TestConfiguration._country)

    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name

    @staticmethod
    def _test_config(config: ConfigParser, country: Optional[AbstractCountry] = None) -> Configuration:
        result: Optional[Configuration] = None
        with NamedTemporaryFile("w", delete=False) as temporary_file:
            config.write(temporary_file)
            temporary_file.flush()

            result = Configuration(temporary_file.name, country or TestConfiguration._country)
        os.remove(temporary_file.name)

        return result

    @staticmethod
    def _country_config(section_name: str, fields: Dict[str, str]) -> ConfigParser:
        config = ConfigParser()
        config.read("./config/test_data.ini")
        config[section_name] = fields
        return config

    @staticmethod
    def _per_wallet_config(fields: Dict[str, str]) -> ConfigParser:
        return TestConfiguration._country_config("country.us", {"timezone": "America/New_York", **fields})

    # Country choices are in the section of the country ([country.us] for rp2_us): a section of another country, or per-wallet settings for a
    # country that always uses universal application, are rejected so that they can't be applied by accident.
    def test_country_section(self) -> None:
        configuration = self._test_config(self._country_config("country.us", {"application_mode": "per_wallet"}))
        self.assertEqual(configuration.application_mode, ApplicationMode.PER_WALLET)
        self.assertIsNone(configuration.per_wallet_configuration)
        self.assertIsNone(TestConfiguration._configuration.application_mode)

        with self.assertRaisesRegex(RP2ValueError, "Invalid application mode 'wallet': valid values are universal, per_wallet"):
            self._test_config(self._country_config("country.us", {"application_mode": "wallet"}))
        with self.assertRaisesRegex(RP2ValueError, "section 'country.jp' is for another country: this is rp2_us, whose section is 'country.us'"):
            self._test_config(self._country_config("country.jp", {"application_mode": "universal"}))
        with self.assertRaisesRegex(RP2ValueError, "section 'per_wallet' has been replaced by 'country.us'"):
            self._test_config(self._country_config("per_wallet", {"timezone": "UTC"}))
        config = self._country_config("country.us", {"application_mode": "per_wallet"})
        config["country.us 2"] = {"timezone": "UTC"}
        with self.assertRaisesRegex(RP2ValueError, "section 'country.us' found multiple times"):
            self._test_config(config)

        # Japan always uses universal application.
        japan = JP()
        configuration = self._test_config(self._country_config("country.jp", {"application_mode": "universal"}), japan)
        self.assertEqual(configuration.application_mode, ApplicationMode.UNIVERSAL)
        with self.assertRaisesRegex(RP2ValueError, "application mode 'per_wallet' is never allowed for country 'jp'"):
            self._test_config(self._country_config("country.jp", {"application_mode": "per_wallet"}), japan)
        with self.assertRaisesRegex(RP2ValueError, "invalid field 'timezone' in section 'country.jp': country 'jp' always uses universal application"):
            self._test_config(self._country_config("country.jp", {"timezone": "Asia/Tokyo"}), japan)
        with self.assertRaisesRegex(RP2ValueError, "section 'country.us' is for another country: this is rp2_jp, whose section is 'country.jp'"):
            self._test_config(self._per_wallet_config({}), japan)

    def test_per_wallet_section(self) -> None:
        # Default rule plus per-asset overrides (Rev. Proc. 2024-28 applies the safe harbor per type of digital asset). Asset suffixes are
        # case-insensitive because the configuration parser lowercases field names.
        configuration = self._test_config(
            self._per_wallet_config(
                {
                    "unused_basis_allocation_method": "fifo",
                    "unused_basis_allocation_wallet_order": "Coinbase/Bob, Coinbase Pro/Bob",
                    "unused_basis_allocation_wallet_order.b1": "Coinbase Pro/Bob, Coinbase/Bob",
                    "unused_basis_allocation_method.B2": "hifo",
                }
            )
        )
        per_wallet_configuration = configuration.per_wallet_configuration
        assert per_wallet_configuration is not None
        self.assertEqual(per_wallet_configuration.timezone_name, "America/New_York")
        self.assertEqual(per_wallet_configuration.get_unused_basis_allocation_method("B1"), "fifo")
        self.assertEqual(per_wallet_configuration.get_unused_basis_allocation_wallet_order("B1"), (Account("Coinbase Pro", "Bob"), Account("Coinbase", "Bob")))
        self.assertEqual(per_wallet_configuration.get_unused_basis_allocation_method("B2"), "hifo")
        self.assertEqual(per_wallet_configuration.get_unused_basis_allocation_wallet_order("B2"), (Account("Coinbase", "Bob"), Account("Coinbase Pro", "Bob")))
        self.assertEqual(per_wallet_configuration.get_unused_basis_allocation_method("B3"), "fifo")
        self.assertEqual(per_wallet_configuration.unused_basis_allocation_method_names, {"fifo", "hifo"})

        # A per-asset override can define a complete rule without a default.
        configuration = self._test_config(
            self._per_wallet_config({"unused_basis_allocation_method.B1": "lifo", "unused_basis_allocation_wallet_order.B1": "Kraken/Alice"})
        )
        assert configuration.per_wallet_configuration is not None
        self.assertEqual(configuration.per_wallet_configuration.get_unused_basis_allocation_method("B1"), "lifo")
        self.assertIsNone(configuration.per_wallet_configuration.get_unused_basis_allocation_method("B2"))

        with self.assertRaisesRegex(RP2ValueError, "refers to an unknown asset 'b9'"):
            self._test_config(self._per_wallet_config({"unused_basis_allocation_method.B9": "fifo"}))
        # Crypto fees on transfers between own wallets are always disposals (IRS FAQ A81 and A97): there is no setting for them anymore.
        with self.assertRaisesRegex(RP2ValueError, "invalid field 'transfer_fee_treatment'"):
            self._test_config(self._per_wallet_config({"transfer_fee_treatment": "disposal"}))
        with self.assertRaisesRegex(RP2ValueError, "invalid field 'timezone.b1'"):
            self._test_config(self._per_wallet_config({"timezone.B1": "UTC"}))
        with self.assertRaisesRegex(RP2ValueError, "the unused basis allocation of B1 has a method or a wallet order, but not both"):
            self._test_config(self._per_wallet_config({"unused_basis_allocation_method.B1": "fifo"}))
        with self.assertRaisesRegex(RP2ValueError, "invalid wallet 'Binance/Bob'"):
            self._test_config(self._per_wallet_config({"unused_basis_allocation_method.B1": "fifo", "unused_basis_allocation_wallet_order.B1": "Binance/Bob"}))
        # Allocation methods are checked when the file is read, against the accounting methods of the country (R13): before, an unknown name
        # was only caught by the command line, and the tax engine received a method object separately from the name in the file.
        with self.assertRaisesRegex(
            RP2ValueError, "invalid unused basis allocation method 'fifi' in section 'country.us': valid values for country 'us' are fifo"
        ):
            self._test_config(self._per_wallet_config({"unused_basis_allocation_method": "fifi", "unused_basis_allocation_wallet_order": "Coinbase/Bob"}))
        with self.assertRaisesRegex(RP2ValueError, "invalid unused basis allocation method 'average'"):
            self._test_config(
                self._per_wallet_config({"unused_basis_allocation_method.B2": "average", "unused_basis_allocation_wallet_order.B2": "Coinbase/Bob"})
            )
        # The timezone is mandatory as soon as the section has a per-wallet setting.
        config = self._per_wallet_config({"unused_basis_allocation_method": "fifo", "unused_basis_allocation_wallet_order": "Coinbase/Bob"})
        del config["country.us"]["timezone"]
        with self.assertRaisesRegex(RP2ValueError, "doesn't contain mandatory field 'timezone'"):
            self._test_config(config)
        config = self._per_wallet_config({})
        del config["country.us"]["timezone"]
        self.assertIsNone(self._test_config(config).per_wallet_configuration)

    # The timezone must be an IANA identifier whose meaning doesn't depend on the computer: UTC or Area/Location (e.g. America/New_York).
    # Abbreviations are rejected: python-dateutil, used before, resolved CST to UTC-6 on a computer set to Chicago time and to UTC+8 on one
    # set to Shanghai time, so the same configuration file gave different results on different computers.
    def test_per_wallet_timezone(self) -> None:
        for name in ("America/New_York", "UTC", "Etc/UTC", "Europe/Rome", "America/Argentina/Buenos_Aires"):
            with self.subTest(name=name):
                configuration = self._test_config(self._per_wallet_config({"timezone": name}))
                assert configuration.per_wallet_configuration is not None
                self.assertEqual(configuration.per_wallet_configuration.timezone.key, name)
        # Abbreviations (even those that IANA keeps for compatibility, like EST and GMT), old-style names and the computer's own time zone.
        for name in ("PST", "CST", "EST", "GMT", "EST5EDT", "Japan", "localtime"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(
                    RP2ValueError, re.escape(f"invalid 'timezone': '{name}' is not an IANA time zone identifier: use UTC or an Area/Location identifier")
                ):
                    self._test_config(self._per_wallet_config({"timezone": name}))
        # Unknown identifiers, wrong case and the special posix/ and right/ variants of the database.
        for name in ("America/New_Yrok", "america/new_york", "posix/America/New_York", "right/America/New_York"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(RP2ValueError, re.escape(f"invalid 'timezone': unknown IANA time zone '{name}': identifiers are case-sensitive")):
                    self._test_config(self._per_wallet_config({"timezone": name}))

    # The same configuration gives the same time zone on computers set to different time zones (see computer_time_zones.py; it can be
    # changed at run time only on Unix).
    @unittest.skipUnless(can_set_computer_time_zone(), "time.tzset() is only available on Unix")
    def test_per_wallet_timezone_on_computers_in_different_time_zones(self) -> None:
        for computer_time_zone in (UTC, US_CENTRAL_TIME, CHINA_TIME, US_PACIFIC_TIME):
            with self.subTest(computer_time_zone=computer_time_zone.description), computer_set_to(computer_time_zone):
                configuration = self._test_config(self._per_wallet_config({}))
                assert configuration.per_wallet_configuration is not None
                # The start of 2025 in New York is 5 AM UTC.
                start_of_2025 = datetime(2025, 1, 1, tzinfo=configuration.per_wallet_configuration.timezone)
                self.assertEqual(start_of_2025, datetime(2025, 1, 1, 5, tzinfo=timezone.utc))
                self.assertEqual(start_of_2025.utcoffset(), timedelta(hours=-5))
                for name in ("CST", "PST", "localtime"):
                    with self.assertRaisesRegex(RP2ValueError, re.escape(f"'{name}' is not an IANA time zone identifier")):
                        self._test_config(self._per_wallet_config({"timezone": name}))

    # The time zone data comes from the system or, where there is none (e.g. on Windows), from the tzdata package, which is a dependency of
    # RP2. Both cases run in a separate Python process: PYTHONTZPATH="" makes it ignore the system data, like on Windows, and the second case
    # also hides the tzdata package.
    def test_per_wallet_timezone_data_sources(self) -> None:
        script = "from rp2.per_wallet_configuration import PerWalletConfiguration\nprint(PerWalletConfiguration(timezone_name='America/New_York').timezone)\n"
        environment = {**os.environ, "PYTHONTZPATH": ""}
        result = subprocess.run([sys.executable, "-c", script], env=environment, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertEqual(result.stdout.strip(), "America/New_York")
        hide_tzdata = "import sys\nsys.modules['tzdata'] = None\n"
        result = subprocess.run([sys.executable, "-c", hide_tzdata + script], env=environment, capture_output=True, text=True, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(
            "Per-wallet configuration: invalid 'timezone': no IANA time zone data on this computer to look up 'America/New_York': install the "
            "tzdata Python package (pip install tzdata)",
            result.stderr,
        )

    def test_config_file(self) -> None:
        config = ConfigParser()
        with self.assertRaisesRegex(RP2ValueError, f" no 'assets' field defined in {Keyword.GENERAL.value} section"):
            self._test_config(config)

        config[Keyword.GENERAL.value] = {}
        with self.assertRaisesRegex(RP2ValueError, f"section '{Keyword.GENERAL.value}' doesn't contain mandatory field 'assets'"):
            self._test_config(config)

        config[Keyword.GENERAL.value][Keyword.ASSETS.value] = ""
        with self.assertRaisesRegex(RP2ValueError, f"field .* in section '{Keyword.GENERAL.value}' cannot be empty"):
            self._test_config(config)

        config[Keyword.GENERAL.value][Keyword.ASSETS.value] = ",,,"
        with self.assertRaisesRegex(RP2ValueError, f"field .* in section '{Keyword.GENERAL.value}' cannot contain empty elements"):
            self._test_config(config)

        config[Keyword.GENERAL.value][Keyword.ASSETS.value] = " ,, ,  ,   "
        with self.assertRaisesRegex(RP2ValueError, f"field .* in section '{Keyword.GENERAL.value}' cannot contain empty elements"):
            self._test_config(config)

        config[Keyword.GENERAL.value][Keyword.ASSETS.value] = "B1"
        with self.assertRaisesRegex(RP2ValueError, f"section '{Keyword.GENERAL.value}' doesn't contain mandatory field .*"):
            self._test_config(config)

        config[Keyword.GENERAL.value][Keyword.ASSETS.value] = "B1, B2"
        with self.assertRaisesRegex(RP2ValueError, f"section '{Keyword.GENERAL.value}' doesn't contain mandatory field .*"):
            self._test_config(config)

        config[Keyword.GENERAL.value][Keyword.EXCHANGES.value] = ""
        with self.assertRaisesRegex(RP2ValueError, f"field .* in section '{Keyword.GENERAL.value}' cannot be empty"):
            self._test_config(config)

        config[Keyword.GENERAL.value][Keyword.EXCHANGES.value] = ",,,"
        with self.assertRaisesRegex(RP2ValueError, f"field .* in section '{Keyword.GENERAL.value}' cannot contain empty elements"):
            self._test_config(config)

        config[Keyword.GENERAL.value][Keyword.EXCHANGES.value] = ",, ,  Coinbase   ,"
        with self.assertRaisesRegex(RP2ValueError, f"field .* in section '{Keyword.GENERAL.value}' cannot contain empty elements"):
            self._test_config(config)

        config[Keyword.GENERAL.value][Keyword.EXCHANGES.value] = "Coinbase"
        with self.assertRaisesRegex(RP2ValueError, f"section '{Keyword.GENERAL.value}' doesn't contain mandatory field .*"):
            self._test_config(config)

        config[Keyword.GENERAL.value][Keyword.EXCHANGES.value] = "BlockFi,Coinbase,Kraken"
        with self.assertRaisesRegex(RP2ValueError, f"section '{Keyword.GENERAL.value}' doesn't contain mandatory field .*"):
            self._test_config(config)

        config[Keyword.GENERAL.value][Keyword.HOLDERS.value] = ""
        with self.assertRaisesRegex(RP2ValueError, f"field .* in section '{Keyword.GENERAL.value}' cannot be empty"):
            self._test_config(config)

        config[Keyword.GENERAL.value][Keyword.HOLDERS.value] = ",,,"
        with self.assertRaisesRegex(RP2ValueError, f"field .* in section '{Keyword.GENERAL.value}' cannot contain empty elements"):
            self._test_config(config)

        config[Keyword.GENERAL.value][Keyword.HOLDERS.value] = "Bob,, ,  ,   "
        with self.assertRaisesRegex(RP2ValueError, f"field .* in section '{Keyword.GENERAL.value}' cannot contain empty elements"):
            self._test_config(config)

        config[Keyword.GENERAL.value][Keyword.HOLDERS.value] = "Bob"
        with self.assertRaisesRegex(RP2ValueError, f"empty '{Keyword.IN_HEADER.value}' section"):
            self._test_config(config)

        config[Keyword.IN_HEADER.value] = {}
        with self.assertRaisesRegex(RP2ValueError, f"section '{Keyword.IN_HEADER.value}' cannot be empty"):
            self._test_config(config)

        config[Keyword.IN_HEADER.value][Keyword.TIMESTAMP.value] = "abc"
        with self.assertRaisesRegex(RP2ValueError, f"invalid column value for field .* in section '{Keyword.IN_HEADER.value}' .*integer was expected.*:"):
            self._test_config(config)

        config[Keyword.IN_HEADER.value][Keyword.TIMESTAMP.value] = ""
        with self.assertRaisesRegex(RP2ValueError, f"invalid column value for field .* in section '{Keyword.IN_HEADER.value}' .*integer was expected.*:"):
            self._test_config(config)

        config[Keyword.IN_HEADER.value][Keyword.TIMESTAMP.value] = "8.8"
        with self.assertRaisesRegex(RP2ValueError, f"invalid column value for field .* in section '{Keyword.IN_HEADER.value}' .*integer was expected.*:"):
            self._test_config(config)

        config[Keyword.IN_HEADER.value][Keyword.TIMESTAMP.value] = "-14"
        with self.assertRaisesRegex(
            RP2ValueError, f"invalid column value for field .* in section '{Keyword.IN_HEADER.value}' .*positive integer was expected.*:"
        ):
            self._test_config(config)

        config[Keyword.IN_HEADER.value][Keyword.TIMESTAMP.value] = "0"
        config[Keyword.IN_HEADER.value]["foobar"] = "66"
        with self.assertRaisesRegex(RP2ValueError, f"invalid column header in section '{Keyword.IN_HEADER.value}': .*"):
            self._test_config(config)

        config[Keyword.IN_HEADER.value] = {
            Keyword.TIMESTAMP.value: "0",
            Keyword.ASSET.value: "6",
            Keyword.EXCHANGE.value: "1",
            Keyword.HOLDER.value: "2",
            Keyword.TRANSACTION_TYPE.value: "5",
            Keyword.SPOT_PRICE.value: "8",
            Keyword.CRYPTO_IN.value: "7",
            Keyword.FIAT_FEE.value: "11",
            Keyword.FIAT_IN_NO_FEE.value: "9",
            Keyword.FIAT_IN_WITH_FEE.value: "10",
            Keyword.NOTES.value: "12",
        }

        config[Keyword.OUT_HEADER.value] = {}
        with self.assertRaisesRegex(RP2ValueError, f"section '{Keyword.OUT_HEADER.value}' cannot be empty"):
            self._test_config(config)

        config[Keyword.OUT_HEADER.value][Keyword.ASSET.value] = "def ghi"
        with self.assertRaisesRegex(RP2ValueError, f"invalid column value for field .* in section '{Keyword.OUT_HEADER.value}' .*integer was expected.*:"):
            self._test_config(config)

        config[Keyword.OUT_HEADER.value][Keyword.ASSET.value] = ""
        with self.assertRaisesRegex(RP2ValueError, f"invalid column value for field .* in section '{Keyword.OUT_HEADER.value}' .*integer was expected.*:"):
            self._test_config(config)

        config[Keyword.OUT_HEADER.value][Keyword.ASSET.value] = "147.222"
        with self.assertRaisesRegex(RP2ValueError, f"invalid column value for field .* in section '{Keyword.OUT_HEADER.value}' .*integer was expected.*:"):
            self._test_config(config)

        config[Keyword.OUT_HEADER.value][Keyword.ASSET.value] = "-903"
        with self.assertRaisesRegex(
            RP2ValueError, f"invalid column value for field .* in section '{Keyword.OUT_HEADER.value}' .*positive integer was expected.*:"
        ):
            self._test_config(config)

        config[Keyword.OUT_HEADER.value][Keyword.ASSET.value] = "0"
        config[Keyword.OUT_HEADER.value]["__dummy"] = "718"
        with self.assertRaisesRegex(RP2ValueError, f"invalid column header in section '{Keyword.OUT_HEADER.value}': .*"):
            self._test_config(config)

        config[Keyword.OUT_HEADER.value] = {
            Keyword.TIMESTAMP.value: "0",
            Keyword.ASSET.value: "6",
            Keyword.EXCHANGE.value: "1",
            Keyword.HOLDER.value: "2",
            Keyword.TRANSACTION_TYPE.value: "5",
            Keyword.SPOT_PRICE.value: "8",
            Keyword.CRYPTO_OUT_NO_FEE.value: "7",
            Keyword.CRYPTO_FEE.value: "9",
            Keyword.NOTES.value: "12",
        }
        with self.assertRaisesRegex(RP2ValueError, f"empty '{Keyword.INTRA_HEADER.value}' section"):
            self._test_config(config)

        config[Keyword.INTRA_HEADER.value] = {}
        with self.assertRaisesRegex(RP2ValueError, f"section '{Keyword.INTRA_HEADER.value}' cannot be empty"):
            self._test_config(config)

        config[Keyword.INTRA_HEADER.value][Keyword.FROM_EXCHANGE.value] = "x y z"
        with self.assertRaisesRegex(RP2ValueError, f"invalid column value for field .* in section '{Keyword.INTRA_HEADER.value}' .*integer was expected.*:"):
            self._test_config(config)

        config[Keyword.INTRA_HEADER.value][Keyword.FROM_EXCHANGE.value] = ""
        with self.assertRaisesRegex(RP2ValueError, f"invalid column value for field .* in section '{Keyword.INTRA_HEADER.value}' .*integer was expected.*:"):
            self._test_config(config)

        config[Keyword.INTRA_HEADER.value][Keyword.FROM_EXCHANGE.value] = "52.76"
        with self.assertRaisesRegex(RP2ValueError, f"invalid column value for field .* in section '{Keyword.INTRA_HEADER.value}' .*integer was expected.*:"):
            self._test_config(config)

        config[Keyword.INTRA_HEADER.value][Keyword.FROM_EXCHANGE.value] = "-55082824"
        with self.assertRaisesRegex(
            RP2ValueError, f"invalid column value for field .* in section '{Keyword.INTRA_HEADER.value}' .*positive integer was expected.*:"
        ):
            self._test_config(config)

        config[Keyword.INTRA_HEADER.value][Keyword.FROM_EXCHANGE.value] = "0"
        config[Keyword.INTRA_HEADER.value]["whatever"] = "349"
        with self.assertRaisesRegex(RP2ValueError, f"invalid column header in section '{Keyword.INTRA_HEADER.value}': .*"):
            self._test_config(config)

        config[Keyword.INTRA_HEADER.value] = {
            Keyword.TIMESTAMP.value: "0",
            Keyword.ASSET.value: "6",
            Keyword.FROM_EXCHANGE.value: "1",
            Keyword.FROM_HOLDER.value: "2",
            Keyword.TO_EXCHANGE.value: "3",
            Keyword.TO_HOLDER.value: "4",
            Keyword.SPOT_PRICE.value: "8",
            Keyword.CRYPTO_SENT.value: "7",
            Keyword.CRYPTO_RECEIVED.value: "10",
            Keyword.NOTES.value: "12",
        }
        self._test_config(config)

        config[Keyword.IN_HEADER.value][Keyword.TIMESTAMP.value] = "8"
        with self.assertRaisesRegex(RP2ValueError, f"fields .* and .* have the same value in section '{Keyword.IN_HEADER.value}': .*"):
            self._test_config(config)
        config[Keyword.IN_HEADER.value][Keyword.TIMESTAMP.value] = "0"

        config[Keyword.OUT_HEADER.value][Keyword.ASSET.value] = "12"
        with self.assertRaisesRegex(RP2ValueError, f"fields .* and .* have the same value in section '{Keyword.OUT_HEADER.value}': .*"):
            self._test_config(config)
        config[Keyword.OUT_HEADER.value][Keyword.ASSET.value] = "6"

        config[Keyword.INTRA_HEADER.value][Keyword.FROM_EXCHANGE.value] = "4"
        with self.assertRaisesRegex(RP2ValueError, f"fields .* and .* have the same value in section '{Keyword.INTRA_HEADER.value}': .*"):
            self._test_config(config)
        config[Keyword.INTRA_HEADER.value][Keyword.FROM_EXCHANGE.value] = "1"

        config[Keyword.GENERAL.value][Keyword.ASSETS.value] = "B1, B2, B1"
        with self.assertRaisesRegex(RP2ValueError, f"field .* in section '{Keyword.GENERAL.value}' contains duplicate elements"):
            self._test_config(config)
        config[Keyword.GENERAL.value][Keyword.ASSETS.value] = "B1, B2"

        config[Keyword.GENERAL.value][Keyword.EXCHANGES.value] = "BlockFi,BlockFi"
        with self.assertRaisesRegex(RP2ValueError, f"field .* in section '{Keyword.GENERAL.value}' contains duplicate elements"):
            self._test_config(config)
        config[Keyword.GENERAL.value][Keyword.EXCHANGES.value] = "BlockFi,Coinbase,Kraken"

        config[Keyword.GENERAL.value][Keyword.HOLDERS.value] = "Bob, Alice, Alice"
        with self.assertRaisesRegex(RP2ValueError, f"field .* in section '{Keyword.GENERAL.value}' contains duplicate elements"):
            self._test_config(config)
        config[Keyword.GENERAL.value][Keyword.HOLDERS.value] = "Bob"

        config[f"{Keyword.GENERAL.value} foo bar"] = config[Keyword.GENERAL.value]
        with self.assertRaisesRegex(RP2ValueError, f"section '{Keyword.GENERAL.value}' found multiple times in configuration file"):
            self._test_config(config)
        del config[f"{Keyword.GENERAL.value} foo bar"]

        config[f"{Keyword.IN_HEADER.value} yy"] = config[Keyword.IN_HEADER.value]
        with self.assertRaisesRegex(RP2ValueError, f"section '{Keyword.IN_HEADER.value}' found multiple times in configuration file"):
            self._test_config(config)
        del config[f"{Keyword.IN_HEADER.value} yy"]

        config[f"{Keyword.OUT_HEADER.value} 1 2 3"] = config[Keyword.OUT_HEADER.value]
        with self.assertRaisesRegex(RP2ValueError, f"section '{Keyword.OUT_HEADER.value}' found multiple times in configuration file"):
            self._test_config(config)
        del config[f"{Keyword.OUT_HEADER.value} 1 2 3"]

        config[f"{Keyword.INTRA_HEADER.value} "] = config[Keyword.INTRA_HEADER.value]
        with self.assertRaisesRegex(RP2ValueError, f"section '{Keyword.INTRA_HEADER.value}' found multiple times in configuration file"):
            self._test_config(config)
        del config[f"{Keyword.INTRA_HEADER.value} "]

        config["__bad_section"] = config[Keyword.IN_HEADER.value]
        with self.assertRaisesRegex(RP2ValueError, "invalid section '__bad_section' found"):
            self._test_config(config)
        del config["__bad_section"]

        config[Keyword.ACCOUNTING_METHODS.value] = {}
        with self.assertRaisesRegex(RP2ValueError, f"section '{Keyword.ACCOUNTING_METHODS.value}' cannot be empty"):
            self._test_config(config)

        config[Keyword.ACCOUNTING_METHODS.value] = {"1218": "fifo"}
        with self.assertRaisesRegex(RP2ValueError, "invalid year value in accounting method section .*integer > 1970 was expected"):
            self._test_config(config)

        config[Keyword.ACCOUNTING_METHODS.value] = {"abc": "fifo"}
        with self.assertRaisesRegex(RP2ValueError, "invalid year value in accounting method section .*integer was expected"):
            self._test_config(config)

        config[Keyword.ACCOUNTING_METHODS.value] = {"1970": "hifo", "2020": "lifo"}

    # R10 of the second review of eprbell/rp2#155: the generators field of the general section is read (before, RP2 looked for a section named
    # generators, so the field was ignored), and its names are resolved to the modules of the report generators of the country: by module
    # name, by name in the package of the report generators (like the defaults of the country) or by short name. An unknown generator, and
    # an unknown field of the general section (INPUT-12), are errors.
    def test_general_section_fields(self) -> None:
        config = ConfigParser()
        config.read("./config/test_data.ini")
        package: str = "rp2.plugin.report"
        want_defaults: Set[str] = {f"{package}.open_positions", f"{package}.opening_allocation", f"{package}.rp2_full_report", f"{package}.us.tax_report_us"}
        self.assertEqual(self._test_config(config).generators, want_defaults)
        for country, names, want_generators in [
            (US(), "open_positions", {f"{package}.open_positions"}),
            (US(), "tax_report_us, us.tax_report_us", {f"{package}.us.tax_report_us"}),
            (US(), f"{package}.rp2_full_report, opening_allocation", {f"{package}.rp2_full_report", f"{package}.opening_allocation"}),
            (JP(), "tax_report_jp, open_positions", {f"{package}.jp.tax_report_jp", f"{package}.open_positions"}),
        ]:
            with self.subTest(country=country.country_iso_code, names=names):
                config[Keyword.GENERAL.value][Keyword.GENERATORS.value] = names
                self.assertEqual(self._test_config(config, country).generators, want_generators)

        # The generators of another country, and modules that aren't generators, are unknown.
        for country, names, unknown_name, available in [
            (US(), "open_positions, tax_report_uss", "tax_report_uss", "open_positions, opening_allocation, rp2_full_report, us.tax_report_us"),
            (JP(), "tax_report_us", "tax_report_us", "jp.tax_report_jp, open_positions, opening_allocation, rp2_full_report"),
            (ES(), "abstract_ods_generator", "abstract_ods_generator", "open_positions, opening_allocation, rp2_full_report"),
        ]:
            with self.subTest(country=country.country_iso_code, names=names):
                config[Keyword.GENERAL.value][Keyword.GENERATORS.value] = names
                with self.assertRaisesRegex(
                    RP2ValueError,
                    f"unknown report generator '{unknown_name}' in field 'generators' of section 'general' \\(available for "
                    f"rp2_{country.country_iso_code}: {available}\\)",
                ):
                    self._test_config(config, country)

        del config[Keyword.GENERAL.value][Keyword.GENERATORS.value]
        config[Keyword.GENERAL.value]["generatorz"] = "open_positions"
        with self.assertRaisesRegex(
            RP2ValueError, "invalid field 'generatorz' in section 'general' \\(its fields are: assets, exchanges, generators, holders\\)"
        ):
            self._test_config(config)

    # R22 of the second review of eprbell/rp2#155: the methods of the accounting_methods section must be accounting methods of the country, like
    # the one given with -m. Before, they were loaded without this check: e.g. rp2_es with "2024 = hifo" used HIFO, although Spain only accepts
    # FIFO. The check happens when the file is read, before any computation.
    def test_accounting_method_section_uses_country_methods(self) -> None:
        config = ConfigParser()
        config.read("./config/test_data.ini")
        for country in (ES(), IE(), JP()):
            # hifo_basis and lofo_basis (R08 of the second review): only the US plugin accepts them.
            for method in ("hifo", "lifo", "lofo", "hifo_basis", "lofo_basis"):
                with self.subTest(country=country.country_iso_code, method=method):
                    config[Keyword.ACCOUNTING_METHODS.value] = {"2020": "fifo", "2024": method}
                    with self.assertRaisesRegex(
                        RP2ValueError,
                        f"invalid accounting method '{method}' for 2024 in section 'accounting_methods': valid values for country "
                        f"'{country.country_iso_code}' are fifo$",
                    ):
                        self._test_config(config, country)
            with self.subTest(country=country.country_iso_code, method="fifo"):
                config[Keyword.ACCOUNTING_METHODS.value] = {"2020": "fifo"}
                want: Dict[int, str] = {2020: "fifo"}
                self.assertEqual(self._test_config(config, country).years_2_accounting_method_names, want)
        # An unknown name is reported at once, with the valid values.
        config[Keyword.ACCOUNTING_METHODS.value] = {"2020": "fifi"}
        with self.assertRaisesRegex(
            RP2ValueError,
            "invalid accounting method 'fifi' for 2020 in section 'accounting_methods': valid values for country 'us' are fifo, hifo, hifo_basis, lifo, "
            "lofo, lofo_basis$",
        ):
            self._test_config(config)
        # All six US methods are accepted, in the order of the file.
        config[Keyword.ACCOUNTING_METHODS.value] = {"2024": "lofo", "2020": "fifo", "2021": "lifo", "2022": "hifo", "2025": "hifo_basis", "2026": "lofo_basis"}
        want_us: Dict[int, str] = {2024: "lofo", 2020: "fifo", 2021: "lifo", 2022: "hifo", 2025: "hifo_basis", 2026: "lofo_basis"}
        self.assertEqual(self._test_config(config).years_2_accounting_method_names, want_us)
        # rp2_es with "2010 = hifo" stops before computing anything and writes no report (it used to write HIFO reports).
        config[Keyword.ACCOUNTING_METHODS.value] = {"2010": "hifo"}
        with TemporaryDirectory() as directory:
            config_path = os.path.join(directory, "es_hifo.ini")
            output_path = os.path.join(directory, "output")
            with open(config_path, "w", encoding="utf-8") as config_file:
                config.write(config_file)
            entry_point = "from rp2.plugin.country.es import rp2_entry\nrp2_entry()\n"
            arguments = [sys.executable, "-c", entry_point, "-n", "-o", output_path, "-p", "es_", config_path, "./input/test_data.ods"]
            result = subprocess.run(arguments, capture_output=True, text=True, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("invalid accounting method 'hifo' for 2010 in section 'accounting_methods'", result.stdout + result.stderr)
            self.assertEqual(os.listdir(output_path) if os.path.exists(output_path) else [], [])

    def test_creation(self) -> None:
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'country' is not of type AbstractCountry: .*"):
            Configuration("./config/test_data.ini", None)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'configuration_path' has non-string value .*"):
            Configuration(None, self._country)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'configuration_path' has non-string value .*"):
            Configuration(111, self._country)  # type: ignore
        with self.assertRaisesRegex(RP2ValueError, "/non/existing/file does not exist"):
            Configuration("/non/existing/file", self._country)
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'from_date' is not of type date"):
            Configuration("./config/test_data.ini", self._country, from_date=None)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'from_date' is not of type date"):
            Configuration("./config/test_data.ini", self._country, from_date="foobar")  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'to_date' is not of type date"):
            Configuration("./config/test_data.ini", self._country, to_date=None)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'to_date' is not of type date"):
            Configuration("./config/test_data.ini", self._country, to_date="foobar")  # type: ignore

    def test_argument_packs(self) -> None:
        self.assertEqual(
            str(self._configuration.get_in_table_constructor_argument_pack([0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120])),
            (
                "{'timestamp': 0, 'asset': 60, 'exchange': 10, 'holder': 20, 'transaction_type': 50, 'spot_price': 80, "
                "'crypto_in': 70, 'fiat_fee': 110, 'fiat_in_no_fee': 90, 'fiat_in_with_fee': 100, 'notes': 120}"
            ),
        )
        self.assertEqual(
            str(self._configuration.get_out_table_constructor_argument_pack([0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120])),
            (
                "{'timestamp': 0, 'asset': 60, 'exchange': 10, 'holder': 20, 'transaction_type': 50, 'spot_price': 80, "
                "'crypto_out_no_fee': 70, 'crypto_fee': 90, 'notes': 120}"
            ),
        )
        self.assertEqual(
            str(self._configuration.get_intra_table_constructor_argument_pack([0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120])),
            (
                "{'timestamp': 0, 'asset': 60, 'from_exchange': 10, 'from_holder': 20, 'to_exchange': 30, 'to_holder': 40, "
                "'spot_price': 80, 'crypto_sent': 70, 'crypto_received': 100, 'notes': 120}"
            ),
        )

        with self.assertRaisesRegex(RP2TypeError, "Parameter 'data' value is not a List"):
            self._configuration.get_in_table_constructor_argument_pack(None)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'data' value is not a List"):
            self._configuration.get_out_table_constructor_argument_pack("foobar")  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'data' value is not a List"):
            self._configuration.get_intra_table_constructor_argument_pack(8)  # type: ignore

        with self.assertRaisesRegex(RP2ValueError, "Parameter 'data' has length .*, but required minimum from in-table headers in .* is .*"):
            self._configuration.get_in_table_constructor_argument_pack([1, 2, 3])
        with self.assertRaisesRegex(RP2ValueError, "Parameter 'data' has length .*, but required minimum from out-table headers in .* is .*"):
            self._configuration.get_out_table_constructor_argument_pack([])
        with self.assertRaisesRegex(RP2ValueError, "Parameter 'data' has length .*, but required minimum from intra-table headers in .* is .*"):
            self._configuration.get_intra_table_constructor_argument_pack([1])

    def test_get_column_position(self) -> None:
        self.assertEqual(self._configuration.get_in_table_column_position("timestamp"), 0)
        self.assertEqual(self._configuration.get_in_table_column_position("asset"), 6)
        self.assertEqual(self._configuration.get_in_table_column_position("exchange"), 1)
        self.assertEqual(self._configuration.get_in_table_column_position("holder"), 2)
        self.assertEqual(self._configuration.get_in_table_column_position("transaction_type"), 5)
        self.assertEqual(self._configuration.get_in_table_column_position("spot_price"), 8)
        self.assertEqual(self._configuration.get_in_table_column_position("crypto_in"), 7)
        self.assertEqual(self._configuration.get_in_table_column_position("fiat_fee"), 11)
        self.assertEqual(self._configuration.get_in_table_column_position("fiat_in_no_fee"), 9)
        self.assertEqual(self._configuration.get_in_table_column_position("fiat_in_with_fee"), 10)
        self.assertEqual(self._configuration.get_in_table_column_position("notes"), 12)

        self.assertEqual(self._configuration.get_out_table_column_position("timestamp"), 0)
        self.assertEqual(self._configuration.get_out_table_column_position("asset"), 6)
        self.assertEqual(self._configuration.get_out_table_column_position("exchange"), 1)
        self.assertEqual(self._configuration.get_out_table_column_position("holder"), 2)
        self.assertEqual(self._configuration.get_out_table_column_position("transaction_type"), 5)
        self.assertEqual(self._configuration.get_out_table_column_position("spot_price"), 8)
        self.assertEqual(self._configuration.get_out_table_column_position("crypto_out_no_fee"), 7)
        self.assertEqual(self._configuration.get_out_table_column_position("crypto_fee"), 9)
        self.assertEqual(self._configuration.get_out_table_column_position("notes"), 12)

        self.assertEqual(self._configuration.get_intra_table_column_position("timestamp"), 0)
        self.assertEqual(self._configuration.get_intra_table_column_position("asset"), 6)
        self.assertEqual(self._configuration.get_intra_table_column_position("from_exchange"), 1)
        self.assertEqual(self._configuration.get_intra_table_column_position("from_holder"), 2)
        self.assertEqual(self._configuration.get_intra_table_column_position("to_exchange"), 3)
        self.assertEqual(self._configuration.get_intra_table_column_position("to_holder"), 4)
        self.assertEqual(self._configuration.get_intra_table_column_position("spot_price"), 8)
        self.assertEqual(self._configuration.get_intra_table_column_position("crypto_sent"), 7)
        self.assertEqual(self._configuration.get_intra_table_column_position("crypto_received"), 10)
        self.assertEqual(self._configuration.get_intra_table_column_position("notes"), 12)

        with self.assertRaisesRegex(RP2TypeError, "Parameter 'input_parameter' has non-string value .*"):
            self._configuration.get_in_table_column_position(None)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'input_parameter' has non-string value .*"):
            self._configuration.get_out_table_column_position(12)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'input_parameter' has non-string value .*"):
            self._configuration.get_intra_table_column_position([1, 2])  # type: ignore

        with self.assertRaisesRegex(RP2ValueError, "Unknown 'input_parameter' .*"):
            self._configuration.get_in_table_column_position("non_existent")
        with self.assertRaisesRegex(RP2ValueError, "Unknown 'input_parameter' .*"):
            self._configuration.get_out_table_column_position("foobar")
        with self.assertRaisesRegex(RP2ValueError, "Unknown 'input_parameter' .*"):
            self._configuration.get_intra_table_column_position("whatever")

    def test_string_representation(self) -> None:
        self.assertEqual(
            str(self._configuration),
            (
                "Configuration(configuration_path=./config/test_data.ini, country=US(country_iso_code=us, "
                "currency_iso_code=usd, long_term_capital_gain_period=365), from_date=non-specified, "
                "to_date=non-specified, in_header={'timestamp': 0, 'asset': 6, 'exchange': 1, 'holder': 2, 'transaction_type': 5, 'spot_price': 8, "
                "'crypto_in': 7, 'fiat_fee': 11, 'fiat_in_no_fee': 9, 'fiat_in_with_fee': 10, 'notes': 12}, out_header={'timestamp': 0, 'asset': 6, "
                "'exchange': 1, 'holder': 2, 'transaction_type': 5, 'spot_price': 8, 'crypto_out_no_fee': 7, 'crypto_fee': 9, 'notes': 12}, "
                "intra_header={'timestamp': 0, 'asset': 6, 'from_exchange': 1, 'from_holder': 2, 'to_exchange': 3, 'to_holder': 4, "
                "'spot_price': 8, 'crypto_sent': 7, 'crypto_received': 10, 'notes': 12}, assets=['B1', 'B2', 'B3', 'B4'], "
                "exchanges=['BlockFi', 'Coinbase', 'Coinbase Pro', 'Kraken'], holders=['Alice', 'Bob'])"
            ),
        )

    def test_internal_id(self) -> None:
        self.assertEqual(13, self._configuration.type_check_internal_id("internal_id", 13))

        with self.assertRaisesRegex(RP2TypeError, "Parameter name is not a string: .*"):
            self._configuration.type_check_internal_id(None, 10)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'internal_id' has non-integer value .*"):
            self._configuration.type_check_internal_id("internal_id", 7.7)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'internal_id' has non-integer value .*"):
            self._configuration.type_check_internal_id("internal_id", None)  # type: ignore

    def test_timestamp(self) -> None:
        date: datetime = self._configuration.type_check_timestamp_from_string("timestamp", "2020-06-21T23:29:03.117Z")
        self.assertEqual(2020, date.year)
        self.assertEqual(6, date.month)
        self.assertEqual(21, date.day)
        self.assertEqual(23, date.hour)
        self.assertEqual(29, date.minute)
        self.assertEqual(3, date.second)
        self.assertEqual(117000, date.microsecond)
        self.assertEqual(tzutc(), date.tzinfo)

        date = self._configuration.type_check_timestamp_from_string("timestamp", "2020-12-01 03:59:49 -04:00")
        self.assertEqual(2020, date.year)
        self.assertEqual(12, date.month)
        self.assertEqual(1, date.day)
        self.assertEqual(3, date.hour)
        self.assertEqual(59, date.minute)
        self.assertEqual(49, date.second)
        self.assertEqual(0, date.microsecond)
        self.assertEqual(tzoffset(None, -14400), date.tzinfo)

        with self.assertRaisesRegex(RP2TypeError, "Parameter name is not a string: .*"):
            self._configuration.type_check_timestamp_from_string(12, "2020-12-01 03:59:49 -04:00")  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'timestamp' has non-string value .*"):
            self._configuration.type_check_timestamp_from_string("timestamp", 2020)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'timestamp' has non-string value .*"):
            self._configuration.type_check_timestamp_from_string("timestamp", None)  # type: ignore
        with self.assertRaisesRegex(RP2ValueError, "Parameter 'timestamp' value has no timezone info: .*"):
            self._configuration.type_check_timestamp_from_string("timestamp", "2020-12-01 03:59:49")
        with self.assertRaisesRegex(RP2ValueError, "hour must be in 0..23"):
            self._configuration.type_check_timestamp_from_string("timestamp", "2020-12-01 25:59:49 +00:00")
        with self.assertRaisesRegex(RP2ValueError, "Unknown string format: .*"):
            self._configuration.type_check_timestamp_from_string("timestamp", "foo bar baz")

    def test_exchange(self) -> None:
        self.assertEqual("Coinbase Pro", self._configuration.type_check_exchange("exchange", "Coinbase Pro"))

        with self.assertRaisesRegex(RP2TypeError, "Parameter name is not a string: .*"):
            self._configuration.type_check_exchange(None, "Coinbase")  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'exchange' has non-string value .*"):
            self._configuration.type_check_exchange("exchange", 34.6)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'exchange' has non-string value .*"):
            self._configuration.type_check_exchange("exchange", None)  # type: ignore
        with self.assertRaisesRegex(RP2ValueError, "Parameter 'exchange' value is not known: .*"):
            self._configuration.type_check_exchange("exchange", "coinbase pro")
        with self.assertRaisesRegex(RP2ValueError, "Parameter 'exchange' value is not known: .*"):
            self._configuration.type_check_exchange("exchange", "Coinbase Proo")

    def test_holder(self) -> None:
        self.assertEqual("Bob", self._configuration.type_check_holder("holder", "Bob"))

        with self.assertRaisesRegex(RP2TypeError, "Parameter name is not a string: .*"):
            self._configuration.type_check_holder(None, "Alice")  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'holder' has non-string value .*"):
            self._configuration.type_check_holder("holder", 34.6)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'holder' has non-string value .*"):
            self._configuration.type_check_holder("holder", None)  # type: ignore
        with self.assertRaisesRegex(RP2ValueError, "Parameter 'holder' value is not known: .*"):
            self._configuration.type_check_holder("holder", "John")

    def test_asset(self) -> None:
        self.assertEqual("B1", self._configuration.type_check_asset("asset", "B1"))
        self.assertEqual("B2", self._configuration.type_check_asset("asset", "B2"))

        with self.assertRaisesRegex(RP2TypeError, "Parameter name is not a string: .*"):
            self._configuration.type_check_asset(None, "B1")  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'asset' has non-string value .*"):
            self._configuration.type_check_asset("asset", 34.6)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'asset' has non-string value .*"):
            self._configuration.type_check_asset("asset", None)  # type: ignore
        with self.assertRaisesRegex(RP2ValueError, "Parameter 'asset' value is not known: .*"):
            self._configuration.type_check_asset("asset", "btc")
        with self.assertRaisesRegex(RP2ValueError, "Parameter 'asset' value is not known: .*"):
            self._configuration.type_check_asset("asset", "qwerty")

    def test_string(self) -> None:
        self.assertEqual("foobar", self._configuration.type_check_string("my_string", "foobar"))

        with self.assertRaisesRegex(RP2TypeError, "Parameter name is not a string: .*"):
            self._configuration.type_check_string(None, "foobar")  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'my_string' has non-string value .*"):
            self._configuration.type_check_string("my_string", [1, 2, 3])  # type: ignore

    def test_int(self) -> None:
        self.assertEqual(5, self._configuration.type_check_int("my_int", 5))
        self.assertEqual(5, self._configuration.type_check_positive_int("my_int", 5))
        self.assertEqual(5, self._configuration.type_check_positive_int("my_int", 5, non_zero=True))

        with self.assertRaisesRegex(RP2TypeError, "Parameter name is not a string: .*"):
            self._configuration.type_check_int(None, 5)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'my_int' has non-integer value .*"):
            self._configuration.type_check_int("my_int", None)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'my_int' has non-integer value .*"):
            self._configuration.type_check_int("my_int", "5")  # type: ignore

        with self.assertRaisesRegex(RP2TypeError, "Parameter name is not a string: .*"):
            self._configuration.type_check_positive_int(None, 5)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'my_int' has non-integer value .*"):
            self._configuration.type_check_positive_int("my_int", None)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'my_int' has non-integer value .*"):
            self._configuration.type_check_positive_int("my_int", "5")  # type: ignore
        with self.assertRaisesRegex(RP2ValueError, "Parameter 'my_int' has non-positive value .*"):
            self._configuration.type_check_positive_int("my_int", -5)
        with self.assertRaisesRegex(RP2ValueError, "Parameter 'my_int' has zero value"):
            self._configuration.type_check_positive_int("my_int", 0, non_zero=True)

    def test_float(self) -> None:
        self.assertEqual(5.5, self._configuration.type_check_float("my_float", 5.5))
        self.assertEqual(5.5, self._configuration.type_check_positive_float("my_float", 5.5))
        self.assertEqual(5.5, self._configuration.type_check_positive_float("my_float", 5.5, non_zero=True))

        with self.assertRaisesRegex(RP2TypeError, "Parameter name is not a string: .*"):
            self._configuration.type_check_float(None, 5.5)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'my_float' has non-numeric value .*"):
            self._configuration.type_check_float("my_float", None)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'my_float' has non-numeric value .*"):
            self._configuration.type_check_float("my_float", "5.5")  # type: ignore

        with self.assertRaisesRegex(RP2TypeError, "Parameter name is not a string: .*"):
            self._configuration.type_check_positive_float(None, 5.5)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'my_float' has non-numeric value .*"):
            self._configuration.type_check_positive_float("my_float", None)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'my_float' has non-numeric value .*"):
            self._configuration.type_check_positive_float("my_float", "5.5")  # type: ignore
        with self.assertRaisesRegex(RP2ValueError, "Parameter 'my_float' has non-positive value .*"):
            self._configuration.type_check_positive_float("my_float", -5.5)
        with self.assertRaisesRegex(RP2ValueError, "Parameter 'my_float' has zero value"):
            self._configuration.type_check_positive_float("my_float", 0, non_zero=True)

    def test_rp2_decimal(self) -> None:
        minus_one: RP2Decimal = RP2Decimal("-1")
        one: RP2Decimal = RP2Decimal("1")

        self.assertEqual(minus_one, self._configuration.type_check_decimal("minus_one", minus_one))
        self.assertEqual(one, self._configuration.type_check_positive_decimal("one", one))

        with self.assertRaisesRegex(RP2TypeError, "Parameter name is not a string: .*"):
            self._configuration.type_check_decimal(None, one)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'my_decimal' has non-RP2Decimal value .*"):
            self._configuration.type_check_decimal("my_decimal", None)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'my_decimal' has non-RP2Decimal value .*"):
            self._configuration.type_check_decimal("my_decimal", "5.5")  # type: ignore

        with self.assertRaisesRegex(RP2TypeError, "Parameter name is not a string: .*"):
            self._configuration.type_check_positive_decimal(None, one)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'my_decimal' has non-RP2Decimal value .*"):
            self._configuration.type_check_positive_decimal("my_decimal", None)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'my_decimal' has non-RP2Decimal value .*"):
            self._configuration.type_check_positive_decimal("my_decimal", "5.5")  # type: ignore
        with self.assertRaisesRegex(RP2ValueError, "Parameter 'my_decimal' has non-positive value .*"):
            self._configuration.type_check_positive_decimal("my_decimal", minus_one)
        with self.assertRaisesRegex(RP2ValueError, "Parameter 'my_decimal' has zero value"):
            self._configuration.type_check_positive_decimal("my_decimal", ZERO, non_zero=True)

    def test_bool(self) -> None:
        self.assertEqual(True, self._configuration.type_check_bool("my_bool", True))
        self.assertEqual(False, self._configuration.type_check_bool("my_bool", False))

        with self.assertRaisesRegex(RP2TypeError, "Parameter name is not a string: .*"):
            self._configuration.type_check_bool(14, True)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'my_bool' has non-bool value .*"):
            self._configuration.type_check_bool("my_bool", None)  # type: ignore
        with self.assertRaisesRegex(RP2TypeError, "Parameter 'my_bool' has non-bool value .*"):
            self._configuration.type_check_bool("my_bool", "True")  # type: ignore


if __name__ == "__main__":
    unittest.main()
