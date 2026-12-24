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

# R06 of the second review of eprbell/rp2#155: a timestamp of the input gives the same instant on every computer and on every day (see
# timestamp_parser.py). Before, python-dateutil read the whole timestamp: a time zone abbreviation took the meaning of the computer's own
# time zone (2024-12-31 23:30:00 CST was UTC-6 on a computer set to Chicago time, UTC+8 on one set to Shanghai time and an error on one set
# to UTC), GMT+3 was UTC-3, a second offset replaced the first, and a missing part of the date came from the current date. C12 of the third
# review: the ISO 8601 times without colons or with the hours only, right after a T (e.g. 20240101T120000Z or 2024-01-01T12Z), and offsets
# like +5:30, which RP2 1.7.2 read, are accepted, and a timestamp without a time of day that RP2 reads gets an error that says so. The tests
# run on this computer and, on Unix, on computers set to other time zones (see computer_time_zones.py).

import re
import unittest
from datetime import date, datetime, time, timedelta, timezone
from typing import Callable, Dict, List, NamedTuple, Tuple

from computer_time_zones import CHINA_TIME, US_CENTRAL_TIME, US_PACIFIC_TIME, UTC, ComputerTimeZone, can_set_computer_time_zone, computer_set_to
from dateutil.parser import parse
from dateutil.tz import tzoffset, tzutc

from rp2.configuration import Configuration
from rp2.rp2_error import RP2ValueError

_COMPUTER_TIME_ZONES: List[ComputerTimeZone] = [UTC, US_CENTRAL_TIME, CHINA_TIME, US_PACIFIC_TIME]


# An accepted timestamp, its instant and its offset from UTC.
class _Accepted(NamedTuple):
    text: str
    instant: datetime
    offset: timedelta


def _utc(year: int, month: int, day: int, hour: int, minute: int, second: int = 0, microsecond: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, second, microsecond, tzinfo=timezone.utc)


# The formats of the input files of this repository (the first six), and other formats that python-dateutil reads.
_ACCEPTED: List[_Accepted] = [
    _Accepted("2020-02-01T11:18Z", _utc(2020, 2, 1, 11, 18), timedelta(0)),
    _Accepted("2021-01-01 00:00:00 +0000", _utc(2021, 1, 1, 0, 0), timedelta(0)),
    _Accepted("2021-07-21T10:02:02Z", _utc(2021, 7, 21, 10, 2, 2), timedelta(0)),
    _Accepted("2020-01-21T18:33:14.342Z", _utc(2020, 1, 21, 18, 33, 14, 342000), timedelta(0)),
    _Accepted("2015-01-01 01:03:01+00:00", _utc(2015, 1, 1, 1, 3, 1), timedelta(0)),
    _Accepted("2020-01-01T03:41-0700", _utc(2020, 1, 1, 10, 41), timedelta(hours=-7)),
    _Accepted("2020-12-01 03:59:49 -04:00", _utc(2020, 12, 1, 7, 59, 49), timedelta(hours=-4)),
    _Accepted("2024-12-31 23:30:00 -06:00", _utc(2025, 1, 1, 5, 30), timedelta(hours=-6)),
    _Accepted("2024-12-31 23:30:00+0530", _utc(2024, 12, 31, 18, 0), timedelta(hours=5, minutes=30)),
    _Accepted("2020-01-21T11:15:00+05", _utc(2020, 1, 21, 6, 15), timedelta(hours=5)),
    _Accepted("01/21/2020 11:15 PM -05:00", _utc(2020, 1, 22, 4, 15), timedelta(hours=-5)),
    _Accepted("Tue, 21 Jan 2020 11:15:00 +0000", _utc(2020, 1, 21, 11, 15), timedelta(0)),
    _Accepted("21 Jan 2020 11:15:00,5 GMT", _utc(2020, 1, 21, 11, 15, 0, 500000), timedelta(0)),
    _Accepted("2020-01-21 11:15:00 UTC", _utc(2020, 1, 21, 11, 15), timedelta(0)),
    _Accepted("2024-02-29 09:05 +01:00", _utc(2024, 2, 29, 8, 5), timedelta(hours=1)),
    # C12 of the third review: the ISO 8601 times without colons or with the hours only, right after a T, and offsets with one-digit hours
    # and minutes.
    _Accepted("20240101T120000Z", _utc(2024, 1, 1, 12, 0), timedelta(0)),
    _Accepted("2024-01-01T12Z", _utc(2024, 1, 1, 12, 0), timedelta(0)),
    _Accepted("20200121T1115-0500", _utc(2020, 1, 21, 16, 15), timedelta(hours=-5)),
    _Accepted("20200121T111500.342+05:30", _utc(2020, 1, 21, 5, 45, 0, 342000), timedelta(hours=5, minutes=30)),
    _Accepted("2020-01-21t111500,5z", _utc(2020, 1, 21, 11, 15, 0, 500000), timedelta(0)),
    _Accepted("2024-12-31 23:30:00+5:30", _utc(2024, 12, 31, 18, 0), timedelta(hours=5, minutes=30)),
    _Accepted("2024-12-31T23:30 -9:30", _utc(2025, 1, 1, 9, 0), timedelta(hours=-9, minutes=-30)),
]

# The forms of the dates, times and time zones of test_forms_of_dates_times_and_time_zones: every date is March 5th, 2024, and each time and
# time zone is listed with its value. The ISO 8601 times without colons or with the hours only must be right after a T that follows the date,
# so they are combined with the ISO 8601 dates only.
_ISO_8601_DATES: List[str] = ["2024-03-05", "20240305"]
_OTHER_DATES: List[str] = ["03/05/2024", "5 Mar 2024", "Tue, 5 Mar 2024"]
_TIMES_AFTER_ISO_8601_DATES: List[Tuple[str, time]] = [
    ("T10:20", time(10, 20)),
    ("T10:20:30", time(10, 20, 30)),
    ("T10:20:30.25", time(10, 20, 30, 250000)),
    ("T1020", time(10, 20)),
    ("T102030", time(10, 20, 30)),
    ("T102030.25", time(10, 20, 30, 250000)),
    ("T102030,25", time(10, 20, 30, 250000)),
    ("T10", time(10, 0)),
    (" 10:20:30", time(10, 20, 30)),
    (" 10:20 PM", time(22, 20)),
]
_TIMES_AFTER_OTHER_DATES: List[Tuple[str, time]] = [
    (" 10:20", time(10, 20)),
    (" 10:20:30,25", time(10, 20, 30, 250000)),
    (" 10:20 PM", time(22, 20)),
    (" 9:05 AM", time(9, 5)),
]
_TIME_ZONES: List[Tuple[str, timedelta]] = [
    ("Z", timedelta(0)),
    (" UTC", timedelta(0)),
    (" GMT", timedelta(0)),
    ("+00:00", timedelta(0)),
    ("+0000", timedelta(0)),
    ("+00", timedelta(0)),
    ("+5", timedelta(hours=5)),
    ("+05:30", timedelta(hours=5, minutes=30)),
    ("+5:30", timedelta(hours=5, minutes=30)),
    ("+0530", timedelta(hours=5, minutes=30)),
    (" -9:30", timedelta(hours=-9, minutes=-30)),
    (" -04:00", timedelta(hours=-4)),
]


# A time and a time zone, with a space between them where they would make one word (e.g. 10:20 PM Z, not 10:20 PMZ, which is a time zone
# name).
def _join(time_text: str, time_zone_text: str) -> str:
    return f"{time_text} {time_zone_text}" if time_text[-1].isalpha() and time_zone_text[0].isalpha() else f"{time_text}{time_zone_text}"


class TestTimestamps(unittest.TestCase):
    def setUp(self) -> None:
        self.maxDiff = None  # pylint: disable=invalid-name

    # Runs check on this computer and, on Unix, on a computer set to each of _COMPUTER_TIME_ZONES.
    def _on_computers_in_different_time_zones(self, check: Callable[[], None]) -> None:
        check()
        if not can_set_computer_time_zone():
            return
        for computer_time_zone in _COMPUTER_TIME_ZONES:
            with self.subTest(computer_time_zone=computer_time_zone.description), computer_set_to(computer_time_zone):
                check()

    def _assert_rejected(self, text: str, message: str) -> None:
        with self.subTest(text=text):
            with self.assertRaisesRegex(RP2ValueError, re.escape(message)):
                Configuration.type_check_timestamp_from_string("timestamp", text)

    # The same instant and offset on every computer. A missing second is 0 (e.g. 2020-02-01T11:18Z), and the time zone has the same tzinfo
    # objects that python-dateutil created before: UTC for Z, UTC, GMT and a zero offset, a fixed offset for the others.
    def test_accepted_timestamps(self) -> None:
        def check() -> None:
            for accepted in _ACCEPTED:
                with self.subTest(text=accepted.text):
                    result = Configuration.type_check_timestamp_from_string("timestamp", accepted.text)
                    self.assertEqual(result, accepted.instant)
                    self.assertEqual(result.utcoffset(), accepted.offset)
            self.assertEqual(Configuration.type_check_timestamp_from_string("timestamp", "2020-06-21T23:29:03.117Z").tzinfo, tzutc())
            self.assertEqual(Configuration.type_check_timestamp_from_string("timestamp", "2020-06-21 23:29:03 +00:00").tzinfo, tzutc())
            self.assertEqual(Configuration.type_check_timestamp_from_string("timestamp", "2020-06-21 23:29:03 -04:00").tzinfo, tzoffset(None, -14400))

        self._on_computers_in_different_time_zones(check)

    # Time zone names and abbreviations are rejected on every computer: before, CST was accepted on computers set to Chicago or Shanghai time,
    # with different meanings.
    def test_time_zone_names_and_abbreviations(self) -> None:
        def check() -> None:
            for name in ("CST", "EST", "PDT", "CET", "IST", "America/New_York"):
                text = f"2024-12-31 23:30:00 {name}"
                self._assert_rejected(text, f"Parameter 'timestamp' value has the time zone '{name}', a name or an abbreviation, whose meaning can")

        self._on_computers_in_different_time_zones(check)

    # A time zone name with an offset: before, GMT+3 was UTC-3 and UTC-5 was UTC+5 (the POSIX sign).
    def test_time_zone_names_with_an_offset(self) -> None:
        for name in ("GMT+3", "UTC-5", "EST-5", "UTC+01:00"):
            self._assert_rejected(f"2024-01-01 10:00:00 {name}", f"Parameter 'timestamp' value has the ambiguous time zone '{name}': a time zone name")

    # More than one time zone: before, the last one was used.
    def test_more_than_one_time_zone(self) -> None:
        for time_zones in ("+01:00 +02:00", "+0100+0200", "Z +01:00", "UTC +01:00"):
            self._assert_rejected(f"2024-01-01T10:00:00{time_zones}", f"Parameter 'timestamp' value has more than one time zone ('{time_zones.strip()}')")

    # The time zone must be at the end, right after the time (or AM/PM), and must be valid.
    def test_time_zone_at_the_end(self) -> None:
        for text, rest in (
            ("Mon Jan 1 10:00:00 UTC 2024", "UTC 2024"),
            ("2024-01-01 10:00:00 +01:00 (CET)", "+01:00 (CET)"),
            ("10:00:00 2024-01-01 +00:00", "2024-01-01 +00:00"),
        ):
            self._assert_rejected(
                text,
                f"Parameter 'timestamp' value must end with its time zone, right after the time: a numeric offset (e.g. +01:00), Z, UTC or GMT, not '{rest}'",
            )
        self._assert_rejected("2024-01-01 10:00:00", "Parameter 'timestamp' value has no timezone info: 2024-01-01 10:00:00")
        self._assert_rejected("2024-01-01 10:00:00 +25:00", "Parameter 'timestamp' value has an invalid time zone offset '+25:00'")
        self._assert_rejected("2024-01-01 10:00:00 +9:60", "Parameter 'timestamp' value has an invalid time zone offset '+9:60'")
        self._assert_rejected(
            "2024-01-01 10:00:00+530",
            "Parameter 'timestamp' value must end with its time zone, right after the time: a numeric offset (e.g. +01:00), Z, UTC or GMT, not '+530'",
        )

    # A date without year, month or day, or with a two-digit year: before, the missing parts came from the current date (Jan 2025 00:00:00Z
    # was January 8th or 9th, depending on the day RP2 ran and on the computer's time zone), and the century of a two-digit year from the
    # current year.
    def test_incomplete_dates(self) -> None:
        def check() -> None:
            for text, missing in (
                ("Jan 2025 00:00:00Z", "day"),
                ("2025 10:00:00 +00:00", "month and day"),
                ("Feb 29 10:00:00 +00:00", "year"),
                ("Monday 10:00:00Z", "year, month and day"),
            ):
                self._assert_rejected(text, f"Parameter 'timestamp' value has no {missing}: a timestamp needs year, month and day")
            self._assert_rejected("01/02/24 10:00:00 +00:00", "Parameter 'timestamp' value has a two-digit year (24): write the year with four digits")

        self._on_computers_in_different_time_zones(check)

    # C12 of the third review: a timestamp without a time of day that RP2 reads gets an error that says so, also with a time zone at the end.
    # Before, a time without a colon (e.g. 1200) got the error that the time zone must be at the end, though it was, and a date with a time
    # zone and no time got python-dateutil's Unknown string format.
    def test_no_time_of_day(self) -> None:
        for text in (
            "2024-01-01",
            "2024-01-01 +00:00",
            "2024-01-01Z",
            "2024-01-01 +05",
            "2024-01-01 1200Z",
            "202401011200Z",
            "2024-01-01 12 PM +00:00",
            "2024-01-01 12h30 +00:00",
        ):
            self._assert_rejected(
                text,
                "Parameter 'timestamp' value has no time of day that RP2 reads: write the hours and minutes with a colon (e.g. 11:15), or an ISO "
                f"8601 time right after a T (e.g. 2020-01-21T11:15, 20200121T1115 or 2020-01-21T11): {text}",
            )

    # Text that python-dateutil can't read, or a date or time that doesn't exist, gets python-dateutil's error, which quotes the whole
    # timestamp, with its time zone, as in RP2 1.7.2 (C12 of the third review). python-dateutil's words depend on the version of Python (e.g.
    # hour must be in 0..23, and with Python 3.14 hour must be in 0..23, not 24).
    def test_python_dateutil_errors(self) -> None:
        for text, error in (
            ("foo bar baz", "Unknown string format"),
            ("foo +01:00", "Unknown string format"),
            ("2024-13-01", "month must be in 1..12"),
            ("2024-01-01T24:00:00Z", "hour must be in 0..23"),
            ("2024-01-01T12.5Z", "Unknown string format"),
            ("2024-02-30 10:00:00 +01:00", "day"),
        ):
            start: str = re.escape("Error parsing parameter 'timestamp': " + error)
            end: str = re.escape(": " + text)
            with self.subTest(text=text):
                with self.assertRaisesRegex(RP2ValueError, f"^{start}.*{end}$"):
                    Configuration.type_check_timestamp_from_string("timestamp", text)

    # C12 of the third review: every combination of these forms of dates, times and time zones is accepted, with the instant that the date,
    # time and time zone give, and it's the instant that python-dateutil gives for the whole text, as in RP2 1.7.2: RP2 rejects some forms
    # that python-dateutil reads, but reads none differently.
    def test_forms_of_dates_times_and_time_zones(self) -> None:
        text_2_instant: Dict[str, datetime] = {
            f"{date_text}{_join(time_text, time_zone_text)}": datetime.combine(date(2024, 3, 5), time_of_day, tzinfo=timezone(offset))
            for dates, times in ((_ISO_8601_DATES, _TIMES_AFTER_ISO_8601_DATES), (_OTHER_DATES, _TIMES_AFTER_OTHER_DATES))
            for date_text in dates
            for time_text, time_of_day in times
            for time_zone_text, offset in _TIME_ZONES
        }
        self.assertEqual(len(text_2_instant), 2 * 10 * 12 + 3 * 4 * 12)
        no_mismatches: List[str] = []
        python_dateutil_mismatches: List[str] = [
            f"{text}: {parse(text).isoformat()} instead of {instant.isoformat()}"
            for text, instant in text_2_instant.items()
            if parse(text) != instant or parse(text).utcoffset() != instant.utcoffset()
        ]
        self.assertEqual(python_dateutil_mismatches, no_mismatches)

        def check() -> None:
            mismatches: List[str] = []
            for text, instant in text_2_instant.items():
                try:
                    result = Configuration.type_check_timestamp_from_string("timestamp", text)
                except RP2ValueError as exc:
                    mismatches.append(f"{text}: {exc}")
                    continue
                if result != instant or result.utcoffset() != instant.utcoffset():
                    mismatches.append(f"{text}: {result.isoformat()} instead of {instant.isoformat()}")
            self.assertEqual(mismatches, no_mismatches)

        self._on_computers_in_different_time_zones(check)


if __name__ == "__main__":
    unittest.main()
