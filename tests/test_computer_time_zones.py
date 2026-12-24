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

# INP-5 of the third review of eprbell/rp2#155: the time zones of the test computers (see computer_time_zones.py) take effect also without
# the system's time zone data, and a time zone that doesn't take effect fails the test that sets it, instead of letting it run in UTC.

import os
import re
import time
import unittest
from datetime import timedelta
from tempfile import TemporaryDirectory
from typing import List, Optional

from computer_time_zones import (
    CHINA_TIME,
    JAPAN_TIME,
    US_CENTRAL_TIME,
    US_EASTERN_TIME,
    US_PACIFIC_TIME,
    UTC,
    ComputerTimeZone,
    can_set_computer_time_zone,
    computer_set_to,
    get_computer_offsets,
)

_COMPUTER_TIME_ZONES: List[ComputerTimeZone] = [UTC, US_CENTRAL_TIME, US_EASTERN_TIME, US_PACIFIC_TIME, CHINA_TIME, JAPAN_TIME]


class TestComputerTimeZones(unittest.TestCase):
    def setUp(self) -> None:
        if not can_set_computer_time_zone():
            self.skipTest("time.tzset() is only available on Unix")
        self.__old_tz: Optional[str] = os.environ.get("TZ")

    # Each time zone has the offsets it states in January and in July (e.g. -6 and -5 hours in US Central time), and the computer's time zone
    # is restored after the with block.
    def test_time_zones(self) -> None:
        for computer_time_zone in _COMPUTER_TIME_ZONES:
            with self.subTest(computer_time_zone=computer_time_zone.description):
                with computer_set_to(computer_time_zone):
                    self.assertEqual(get_computer_offsets(), (computer_time_zone.january_offset, computer_time_zone.july_offset))
                self.assertEqual(os.environ.get("TZ"), self.__old_tz)

    # A time zone that doesn't take effect fails before the with block runs: e.g. a name that the C library doesn't know is UTC, like an IANA
    # name on a computer without time zone data.
    def test_time_zone_that_does_not_take_effect(self) -> None:
        unknown = ComputerTimeZone("US Central time", "Nowhere/Unknown", timedelta(hours=-6), timedelta(hours=-5))
        block_ran: bool = False
        with self.assertRaisesRegex(
            AssertionError,
            re.escape(
                "TZ=Nowhere/Unknown didn't set the computer to US Central time: its offset is UTC+00:00 in January and UTC+00:00 in July, "
                "instead of UTC-06:00 and UTC-05:00"
            ),
        ):
            with computer_set_to(unknown):
                block_ran = True
        self.assertFalse(block_ran)
        self.assertEqual(os.environ.get("TZ"), self.__old_tz)

    # Without time zone data the time zones still take effect. TZDIR, the directory of the time zone data for the GNU C library, names an
    # empty directory (other C libraries, e.g. on macOS, ignore it, and use the system's data).
    def test_without_time_zone_data(self) -> None:
        old_tzdir: Optional[str] = os.environ.get("TZDIR")
        with TemporaryDirectory() as empty_directory:
            os.environ["TZDIR"] = empty_directory
            try:
                for computer_time_zone in _COMPUTER_TIME_ZONES:
                    with self.subTest(computer_time_zone=computer_time_zone.description), computer_set_to(computer_time_zone):
                        self.assertEqual(get_computer_offsets(), (computer_time_zone.january_offset, computer_time_zone.july_offset))
            finally:
                if old_tzdir is None:
                    os.environ.pop("TZDIR", None)
                else:
                    os.environ["TZDIR"] = old_tzdir
                # The computer's time zone was restored while TZDIR named the empty directory: read it again with the time zone data.
                time.tzset()


if __name__ == "__main__":
    unittest.main()
