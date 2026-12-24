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

# The time zones of the computers on which tests check that the results don't depend on the computer's own time zone (INP-5 of the third
# review of eprbell/rp2#155). The TZ environment variable sets the computer's time zone, and it can be changed at run time only on Unix
# (time.tzset). These time zones are POSIX time zone strings, which the C library reads without the system's time zone data: e.g.
# CST6CDT,M3.2.0,M11.1.0 is US Central time, called CST and 6 hours behind UTC, and called CDT in summer, from the second Sunday of March
# (M3.2.0) to the first Sunday of November (M11.1.0). An IANA name (e.g. America/Chicago) needs that data: without it, the C library silently
# uses UTC, and a test would pass without testing the time zone. So computer_set_to() also checks the computer's offset from UTC in January
# and in July, and fails if it isn't the one of the time zone.

import os
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Iterator, NamedTuple, Optional, Tuple


# The time zone of a test computer.
class ComputerTimeZone(NamedTuple):
    # What it is, for the names of subtests (e.g. US Central time).
    description: str
    # The POSIX time zone string, for the TZ environment variable (e.g. CST6CDT,M3.2.0,M11.1.0).
    posix_string: str
    # The offset from UTC in January and in July (e.g. -6 and -5 hours for US Central time).
    january_offset: timedelta
    july_offset: timedelta


UTC: ComputerTimeZone = ComputerTimeZone("UTC", "UTC0", timedelta(0), timedelta(0))
US_CENTRAL_TIME: ComputerTimeZone = ComputerTimeZone("US Central time", "CST6CDT,M3.2.0,M11.1.0", timedelta(hours=-6), timedelta(hours=-5))
US_EASTERN_TIME: ComputerTimeZone = ComputerTimeZone("US Eastern time", "EST5EDT,M3.2.0,M11.1.0", timedelta(hours=-5), timedelta(hours=-4))
US_PACIFIC_TIME: ComputerTimeZone = ComputerTimeZone("US Pacific time", "PST8PDT,M3.2.0,M11.1.0", timedelta(hours=-8), timedelta(hours=-7))
# China and Japan have no daylight saving time. A POSIX offset has the opposite sign of the usual one: CST-8 is 8 hours ahead of UTC.
CHINA_TIME: ComputerTimeZone = ComputerTimeZone("China time", "CST-8", timedelta(hours=8), timedelta(hours=8))
JAPAN_TIME: ComputerTimeZone = ComputerTimeZone("Japan time", "JST-9", timedelta(hours=9), timedelta(hours=9))

# The instants in January and in July at which the offsets are checked.
_JANUARY: datetime = datetime(2024, 1, 15, 12, tzinfo=timezone.utc)
_JULY: datetime = datetime(2024, 7, 15, 12, tzinfo=timezone.utc)


# True if the tests can change the computer's time zone: only on Unix.
def can_set_computer_time_zone() -> bool:
    return hasattr(time, "tzset")


# The computer's offsets from UTC in January and in July, in its current time zone (e.g. -6 and -5 hours in US Central time).
def get_computer_offsets() -> Tuple[timedelta, timedelta]:
    return _get_computer_offset(_JANUARY), _get_computer_offset(_JULY)


# Sets the computer's time zone for the duration of the with block, and then restores the previous one. Fails with an AssertionError,
# before the block runs, if the time zone doesn't take effect: e.g. with an IANA name on a computer without time zone data.
@contextmanager
def computer_set_to(computer_time_zone: ComputerTimeZone) -> Iterator[None]:
    old_tz: Optional[str] = os.environ.get("TZ")
    os.environ["TZ"] = computer_time_zone.posix_string
    time.tzset()
    try:
        january_offset, july_offset = get_computer_offsets()
        if (january_offset, july_offset) != (computer_time_zone.january_offset, computer_time_zone.july_offset):
            raise AssertionError(
                f"TZ={computer_time_zone.posix_string} didn't set the computer to {computer_time_zone.description}: its offset is "
                f"{_format_offset(january_offset)} in January and {_format_offset(july_offset)} in July, instead of "
                f"{_format_offset(computer_time_zone.january_offset)} and {_format_offset(computer_time_zone.july_offset)}"
            )
        yield
    finally:
        if old_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old_tz
        time.tzset()


def _get_computer_offset(instant: datetime) -> timedelta:
    return timedelta(seconds=time.localtime(instant.timestamp()).tm_gmtoff)


# An offset as text, e.g. UTC-06:00.
def _format_offset(offset: timedelta) -> str:
    seconds: int = int(offset.total_seconds())
    return f"UTC{'-' if seconds < 0 else '+'}{abs(seconds) // 3600:02d}:{abs(seconds) % 3600 // 60:02d}"
