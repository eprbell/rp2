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

import re
from datetime import datetime, tzinfo
from typing import List, Pattern

from dateutil import tz
from dateutil.parser import parse, parserinfo

from rp2.rp2_error import RP2ValueError

# The timestamps of the input are read so that the same text gives the same instant on every computer and on every day (R06 of the second
# review of eprbell/rp2#155). A timestamp has:
# - a date with year (four digits), month and day, in any order and format that python-dateutil reads (e.g. 2020-01-21, 20200121,
#   01/21/2020 or 21 Jan 2020);
# - a time of day with hours and minutes separated by a colon, and optional seconds and fraction of a second (e.g. 11:15, 11:15:00 or
#   11:15:00.342), optionally followed by AM or PM. Right after a T that follows the date, the time can also be written in the other forms
#   of ISO 8601 (C12 of the third review): without colons, or with the hours only (e.g. 20200121T111500, 2020-01-21T1115 or 2020-01-21T11,
#   which is 11:00). Missing minutes and seconds are 0;
# - a time zone at the end, right after the time: a numeric offset (e.g. +01:00, +1:00, -0500 or +05), or Z, UTC or GMT.
# Examples: 2020-01-21 11:15:00+00:00, 2020-02-01T11:18Z, 20200201T1118Z and 01/21/2020 11:15 PM -05:00. RP2 reads the time zone itself,
# and python-dateutil reads the date and the time without it. Before, python-dateutil read the whole timestamp, and these gave different
# results on different computers or days, so they are rejected, with an error that says what to write instead:
# - a time zone name or abbreviation (e.g. CST or America/Chicago): python-dateutil read an abbreviation that matches the computer's own time
#   zone as that zone, so 2024-12-31 23:30:00 CST was at UTC-6 on a computer set to Chicago time, at UTC+8 on one set to Shanghai time and an
#   error on one set to UTC;
# - a time zone name with an offset (e.g. GMT+3 or UTC-5): in common usage GMT+3 is 3 hours ahead of UTC, but python-dateutil reads it with
#   the POSIX sign, as 3 hours behind (UTC-03:00);
# - more than one time zone (e.g. 10:00:00+01:00 +02:00): python-dateutil kept the last one;
# - a date without year, month or day (e.g. Jan 2025 00:00:00Z): python-dateutil took the missing part from the current date, so the
#   result depended on the day RP2 ran (January 8th or 9th, depending also on the computer's time zone);
# - a two-digit year (e.g. 01/02/24): its century depended on the current year.
# Other forms that python-dateutil read are rejected too, because RP2 needs to find the time, and then the time zone right after it:
# - a time without a colon, other than right after a T (e.g. 2024-01-01 1200Z, 2024-01-01 12 PM +00:00 or 2024-01-01 12h30 +00:00): a
#   number without a colon can be a year or a time (e.g. 1200 is a year in 5 Mar 1200 10:00, and noon in 2024-03-05 1200);
# - a time zone that isn't right after the time (e.g. Mon Jan 1 10:00:00 UTC 2024, the output of the Unix date command), or that has text
#   after it (e.g. 10:00:00+01:00 (CET)).
# ISO 8601 week dates (e.g. 2020-W04-2) and ordinal dates (e.g. 2020-021) are rejected, as before.

# The time of day: hours and minutes, and optional seconds and fraction of a second (e.g. 11:15 or 11:15:00.342), not after a sign, a digit or
# a colon, so that the hours and minutes of an offset (e.g. +00:00) aren't taken for a time. Or, right after a T that follows a digit of the
# date, the ISO 8601 forms without colons: hours, hours and minutes, or hours, minutes and seconds with an optional fraction (e.g. T11, T1115
# or T111500.342), not followed by a digit, a colon or a decimal mark (e.g. T11.5, an hour with a fraction, isn't a time of day).
_TIME_OF_DAY: Pattern[str] = re.compile(r"(?<![\d:+-])\d{1,2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?|(?<=\d[Tt])\d{2}(?:\d{2}(?:\d{2}(?:[.,]\d+)?)?)?(?![\d:.,])")
# AM or PM after the time of day (e.g. PM, pm or p.m.).
_AM_PM: Pattern[str] = re.compile(r"\s*[AaPp]\.?\s?[Mm]\.?(?![A-Za-z])")
# A valid time zone: Z, UTC or GMT, or a numeric offset: hours and minutes with a colon (e.g. +01:00 or +5:30), hours and minutes without a
# colon (e.g. -0500), or hours only (e.g. +05 or +5).
_TIME_ZONE: Pattern[str] = re.compile(r"(?P<utc>Z|z|UTC|GMT)|(?P<sign>[+-])(?P<offset>\d{1,2}:\d{2}|\d{4}|\d{1,2})")
# What can't be a valid time zone, for the error messages: a name with an offset (e.g. GMT+3), more than one time zone (e.g. +01:00 +02:00)
# and a name or an abbreviation (e.g. CST or America/Chicago).
_TIME_ZONE_NAME_WITH_OFFSET: Pattern[str] = re.compile(r"[A-Za-z]+[+-]\d")
_TIME_ZONES: Pattern[str] = re.compile(r"(?:\s*(?:[+-]\d{1,4}(?::\d{2})?|Z|z|UTC|GMT)){2,}\s*")
_TIME_ZONE_NAME: Pattern[str] = re.compile(r"[A-Za-z][A-Za-z0-9_/+-]*")
# The time zones at the end of a timestamp without a time of day (e.g. +00:00 in 2024-01-01 +00:00, or Z in 2024-01-01Z), which
# python-dateutil can't read without a time. An offset with the hours only (e.g. +05) must be after a space, so that the end of a date (e.g.
# -01 in 2024-13-01) isn't taken for one.
_TIME_ZONES_AT_THE_END: Pattern[str] = re.compile(r"(?:\s*(?:Z|z|UTC|GMT|[+-]\d{1,2}:\d{2}|[+-]\d{4})|\s+[+-]\d{1,2})+\s*$")
# The two dates from which python-dateutil takes the parts that a timestamp doesn't have: a part that differs in the two results is missing.
# Both are in leap years and in months with 31 days, so that any day of the input fits in them (e.g. February 29th without a year).
_DEFAULT_DATE_1: datetime = datetime(1904, 1, 1)
_DEFAULT_DATE_2: datetime = datetime(1908, 3, 3)


class _TwoDigitYearError(ValueError):
    def __init__(self, year: int) -> None:
        super().__init__(f"two-digit year {year}")
        self.year: int = year


# Rejects two-digit years: python-dateutil would add the century that puts them within 50 years of the current year (e.g. 24 is 2024 in 2026,
# and 2124 in 2075).
class _FourDigitYearParserInfo(parserinfo):
    def convertyear(self, year: int, century_specified: bool = False) -> int:
        if year < 100 and not century_specified:
            raise _TwoDigitYearError(year)
        return super().convertyear(year, century_specified)


_PARSER_INFO: _FourDigitYearParserInfo = _FourDigitYearParserInfo()


# The instant of a timestamp of the input (see the rules above). name is the name of the field (e.g. timestamp), for the error messages.
def parse_timestamp(name: str, value: str) -> datetime:
    time_of_day = _TIME_OF_DAY.search(value)
    if time_of_day is None:
        # Text that python-dateutil can't read gets its error (e.g. Unknown string format: foo), and the rest gets RP2's: a date with a time
        # zone and no time (e.g. 2024-01-01 +00:00), or with a time that RP2 doesn't read (e.g. 2024-01-01 1200Z).
        _parse_date_and_time(name, value, _TIME_ZONES_AT_THE_END.sub("", value), _DEFAULT_DATE_1)
        raise RP2ValueError(
            f"Parameter '{name}' value has no time of day that RP2 reads: write the hours and minutes with a colon (e.g. 11:15), or an ISO "
            f"8601 time right after a T (e.g. 2020-01-21T11:15, 20200121T1115 or 2020-01-21T11): {value}"
        )
    am_pm = _AM_PM.match(value, time_of_day.end())
    time_zone_start = am_pm.end() if am_pm is not None else time_of_day.end()
    time_zone = _get_time_zone(name, value, value[time_zone_start:].strip())
    date_and_time = value[:time_zone_start]
    result = _parse_date_and_time(name, value, date_and_time, _DEFAULT_DATE_1)
    if result.tzinfo is not None:
        raise RP2ValueError(f"Parameter '{name}' value must have its time zone at the end, right after the time: {value}")
    other_result = _parse_date_and_time(name, value, date_and_time, _DEFAULT_DATE_2)
    missing_parts: List[str] = [
        part
        for part, first, second in (
            ("year", result.year, other_result.year),
            ("month", result.month, other_result.month),
            ("day", result.day, other_result.day),
        )
        if first != second
    ]
    if missing_parts:
        missing: str = missing_parts[0] if len(missing_parts) == 1 else f"{', '.join(missing_parts[:-1])} and {missing_parts[-1]}"
        raise RP2ValueError(
            f"Parameter '{name}' value has no {missing}: a timestamp needs year, month and day (a missing one would come from the day RP2 " f"runs): {value}"
        )
    return result.replace(tzinfo=time_zone)


# The time zone at the end of a timestamp (see the rules above), with the same tzinfo objects that python-dateutil creates: UTC for a zero
# offset, Z, UTC and GMT, and a fixed offset for the others.
def _get_time_zone(name: str, value: str, text: str) -> tzinfo:
    if not text:
        raise RP2ValueError(f"Parameter '{name}' value has no timezone info: {value}")
    match = _TIME_ZONE.fullmatch(text)
    if match is not None:
        if match.group("utc"):
            return tz.UTC
        offset: str = match.group("offset")
        # The hours and minutes of the offset: e.g. 5 and 30 in +05:30, +5:30 and +0530, and 5 and 0 in +05 and +5.
        if ":" in offset:
            hours_text, minutes_text = offset.split(":")
        elif len(offset) == 4:
            hours_text, minutes_text = offset[:2], offset[2:]
        else:
            hours_text, minutes_text = offset, "0"
        hours: int = int(hours_text)
        minutes: int = int(minutes_text)
        if hours > 23 or minutes > 59:
            raise RP2ValueError(f"Parameter '{name}' value has an invalid time zone offset '{text}': {value}")
        sign: str = match.group("sign")
        seconds = (hours * 3600 + minutes * 60) * (-1 if sign == "-" else 1)
        return tz.UTC if seconds == 0 else tz.tzoffset(None, seconds)
    if _TIME_ZONE_NAME_WITH_OFFSET.match(text):
        raise RP2ValueError(
            f"Parameter '{name}' value has the ambiguous time zone '{text}': a time zone name with an offset has opposite meanings (e.g. "
            f"GMT+3 is 3 hours ahead of UTC in common usage, and 3 hours behind in POSIX and for the date parser). Write only the numeric "
            f"offset (e.g. +03:00 for 3 hours ahead of UTC): {value}"
        )
    if _TIME_ZONES.fullmatch(text):
        raise RP2ValueError(f"Parameter '{name}' value has more than one time zone ('{text}'): write only one: {value}")
    if _TIME_ZONE_NAME.fullmatch(text):
        raise RP2ValueError(
            f"Parameter '{name}' value has the time zone '{text}', a name or an abbreviation, whose meaning can depend on the computer (e.g. "
            f"CST is US Central time on some computers and China time on others) or on the date. Write a numeric offset (e.g. -06:00), Z or "
            f"UTC: {value}"
        )
    raise RP2ValueError(
        f"Parameter '{name}' value must end with its time zone, right after the time: a numeric offset (e.g. +01:00), Z, UTC or GMT, not " f"'{text}': {value}"
    )


# The date and time of a timestamp (value), which python-dateutil reads from text (e.g. the timestamp without its time zone), with the parts
# that it doesn't have taken from default. The result has a time zone if python-dateutil found one in text.
def _parse_date_and_time(name: str, value: str, text: str, default: datetime) -> datetime:
    try:
        return parse(text, parserinfo=_PARSER_INFO, default=default)
    except _TwoDigitYearError as exc:
        raise RP2ValueError(
            f"Parameter '{name}' value has a two-digit year ({exc.year:02d}): write the year with four digits, because the century of a "
            f"two-digit year would depend on the current year: {value}"
        ) from exc
    except Exception as exc:
        message: str = str(exc)
        # python-dateutil's errors end with the text it read: they quote the whole timestamp instead, with its time zone (e.g. hour must be in
        # 0..23: 2024-01-01T24:00:00Z, not 2024-01-01T24:00:00).
        if message.endswith(f": {text}"):
            message = f"{message[:len(message) - len(text)]}{value}"
        raise RP2ValueError(f"Error parsing parameter '{name}': {message}") from exc
