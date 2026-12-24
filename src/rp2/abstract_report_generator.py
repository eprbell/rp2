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


from datetime import date
from pathlib import Path, PurePath
from typing import Dict, List, TypeVar

from rp2.abstract_country import AbstractCountry
from rp2.computed_data import ComputedData
from rp2.rp2_error import RP2ValueError

# The characters that the prefix of the output files (-p) can't contain, on every system (see check_output_file_prefix()).
_FORBIDDEN_PREFIX_CHARACTERS: List[str] = ["/", "\\", ":"]

_PathT = TypeVar("_PathT", bound=PurePath)


# The prefix of the output files is prepended to their names (see AbstractODSGenerator._get_output_file_path()), so it can't put them anywhere
# but in the output directory, on any system. It can't contain:
# - / or \, which would put them in a directory: e.g. -p reports/2025_;
# - :, which on Windows names a drive or, on NTFS, a stream of a file. Examples with the output directory on drive D: -p C:x_ would put the
#   reports in the current directory of drive C, outside the output directory (C09 of the third review of eprbell/rp2#155), -p D:x_ would
#   name them x_..., and -p report:stream_ would hide each report in a stream of a file named report.
# The command line rejects such a prefix before computing anything, and the report generators reject it too (for the Python API).
def check_output_file_prefix(output_file_prefix: str) -> None:
    forbidden_characters = [character for character in _FORBIDDEN_PREFIX_CHARACTERS if character in output_file_prefix]
    if forbidden_characters:
        listed_characters = " and ".join(f"'{character}'" for character in forbidden_characters)
        raise RP2ValueError(
            f"'{output_file_prefix}' contains {listed_characters}: the prefix is prepended to the file names of the reports, and can't contain /, "
            "\\ or :, which would name a directory, a drive or a stream of a file: use -o for the output directory"
        )


# The path of an output file named file_name in the output directory. The file must be directly in the output directory, with exactly that
# name, on any system, otherwise RP2 stops instead of writing it. Examples with Windows paths: D:\out / "C:x_fifo_open_positions.ods" is
# C:x_fifo_open_positions.ods, a file in the current directory of drive C, and D:\out / "D:x_fifo_open_positions.ods" is
# D:\out\x_fifo_open_positions.ods, with another name. check_output_file_prefix() rejects the prefixes that cause it: this is a safety net for
# the file names that reach this point. It works with the paths of any system (e.g. PureWindowsPath in the tests).
def get_output_file_path(output_dir_path: _PathT, file_name: str) -> _PathT:
    result = output_dir_path / file_name
    if result.parent != output_dir_path or result.name != file_name:
        raise RP2ValueError(f"The output file name '{file_name}' isn't a file name in the output directory {output_dir_path}: it would be {result}")
    return result


class AbstractReportGenerator:
    def generate(
        self,
        country: AbstractCountry,
        years_2_accounting_method_names: Dict[int, str],
        asset_to_computed_data: Dict[str, ComputedData],
        output_dir_path: str,
        output_file_prefix: str,
        from_date: date,
        to_date: date,
        generation_language: str,
    ) -> None:
        raise NotImplementedError("Abstract method: it must be implemented in the plugin class")

    # The output files of the generator that are records the user may have to keep (e.g. the opening allocation report, which can be part
    # of the allocation records in the US). The command line never deletes or overwrites them: if an earlier run left one in the output
    # directory, it's renamed with the time it was written, whether this run writes that file or not (see StagedOutput). Returns their
    # paths for the same parameters as generate(), whether this run writes the files or not. Most reports are replaced by each run: by
    # default no file is kept.
    def get_kept_output_file_paths(  # pylint: disable=unused-argument
        self, years_2_accounting_method_names: Dict[int, str], output_dir_path: str, output_file_prefix: str
    ) -> List[Path]:
        return []

    @classmethod
    def get_name(cls) -> str:
        return f"{cls.__module__.rsplit('.', 1)[1]}"
