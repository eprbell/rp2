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

import errno
import os
import secrets
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path
from types import TracebackType
from typing import Iterable, List, NamedTuple, Optional, Type

from rp2.logger import LOGGER
from rp2.rp2_error import RP2RuntimeError

# The file of the output directory that a run locks while it moves its reports there (see _OutputDirectoryLock).
_LOCK_FILE_NAME: str = ".rp2_publish.lock"
# How long a run waits for another run to finish moving its reports into the same output directory (in seconds), and how often it checks.
_LOCK_TIMEOUT: float = 60.0
_LOCK_RETRY_INTERVAL: float = 0.1

# Locks of the operating system on an open file, which exclude every other open file (also in the same process) and which the system releases
# when the file is closed or the process ends, even if it's killed. _try_lock() locks without waiting: it returns False if another open file
# holds the lock, and raises OSError if the file system doesn't support locks.
if sys.platform == "win32":
    # msvcrt exists only on Windows: pylint can't import it on the other systems.
    import msvcrt  # pylint: disable=import-error

    def _try_lock(file_descriptor: int) -> bool:
        try:
            # The first byte of the file (the file is empty: Windows can lock bytes after its end).
            msvcrt.locking(file_descriptor, msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EDEADLOCK):
                return False
            raise
        return True

    def _unlock(file_descriptor: int) -> None:
        msvcrt.locking(file_descriptor, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _try_lock(file_descriptor: int) -> bool:
        try:
            fcntl.flock(file_descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

    def _unlock(file_descriptor: int) -> None:
        fcntl.flock(file_descriptor, fcntl.LOCK_UN)


# A file moved by StagedOutput.publish(): undoing it moves the file back.
class _Move(NamedTuple):
    source: Path
    destination: Path


# The output directory of a run of the command line. The report generators write the reports of the run in a staging directory inside the
# output directory, and the reports are moved into the output directory only when all of them are written: if a generator fails, the output
# directory stays as it was, without missing, half-written, or a mix of old and new reports. Example: if the third report generator of a run
# fails, the two reports already written are discarded with the staging directory, and the reports of the earlier run stay in place.
# Files that are records the user may have to keep (see AbstractReportGenerator.get_kept_output_file_paths()) are never deleted or
# overwritten: if an earlier run left one, it's renamed with the time it was written. Example: crypto_example_fifo_opening_allocation.ods,
# written by an earlier run on December 8th, 2026 at 01:02:03, becomes crypto_example_fifo_opening_allocation_2026-12-08_010203.ods, and the
# file of this run takes its name. If this run doesn't write that file (e.g. its report ends before the switch to per-wallet application),
# the earlier file is renamed all the same, so that the output directory doesn't mix it with the reports of this run.
# Runs that use the same output directory move their reports there one at a time (see _OutputDirectoryLock): writing the reports in the
# staging directories can happen at the same time.
# If the run ends abruptly while it moves the reports (e.g. it's killed), nothing is undone and the staging directory stays: the reports of
# earlier runs that it had already replaced are only in its .replaced_ directory (see publish()). Example: killed right after it moves the
# full report of the earlier run there, the run leaves its new Open Positions report in the output directory and the earlier one in
# .replaced_, where it may be the only copy of prices entered by hand. docs/output_files.md tells users what to do with such a directory.
class StagedOutput:
    def __init__(self, output_dir: Path) -> None:
        self.__output_dir: Path = output_dir
        self.__staging_dir: Path = _create_directory(output_dir, ".rp2_new_reports_")
        self.__is_published: bool = False
        # True if a failed publish() couldn't put back some file: discard() then keeps the staging directory, which can contain it.
        self.__has_unrestored_files: bool = False

    # Where the report generators write the reports of this run.
    @property
    def staging_dir(self) -> Path:
        return self.__staging_dir

    # Moves the reports of this run into the output directory, and renames the files of earlier runs that must be kept (kept_file_names, in
    # the output directory). The other reports of earlier runs with the same names are replaced. Every move is undone if one fails (e.g. on
    # Windows, a report of an earlier run that is open in a spreadsheet program can't be replaced): the output directory is then as it was.
    # The moves, from the choice of the names of the kept files to the undo, happen while this run holds the lock of the output directory,
    # so they can't mix with those of another run (see _OutputDirectoryLock).
    # Returns the paths of the reports in the output directory.
    def publish(self, kept_file_names: Iterable[str]) -> List[Path]:
        staged_paths: List[Path] = sorted(self.__staging_dir.iterdir())
        # The replaced reports wait here until all the reports of this run are in place.
        replaced_dir: Path = _create_directory(self.__staging_dir, ".replaced_")
        moves: List[_Move] = []
        kept_moves: List[_Move] = []
        with _OutputDirectoryLock(self.__output_dir):
            try:
                for name in sorted(set(kept_file_names)):
                    path = self.__output_dir / name
                    if path.exists():
                        kept_moves.append(self.__move(path, _get_kept_file_path(path), moves))
                for staged_path in staged_paths:
                    path = self.__output_dir / staged_path.name
                    if path.exists():
                        self.__move(path, replaced_dir / staged_path.name, moves)
                    self.__move(staged_path, path, moves)
            except BaseException:
                self.__undo(moves)
                raise
        self.__is_published = True
        for move in kept_moves:
            LOGGER.info("Kept %s, written by an earlier run, as %s", move.source.name, move.destination.resolve())
        result: List[Path] = [self.__output_dir / staged_path.name for staged_path in staged_paths]
        for path in result:
            LOGGER.info("Output file: %s", path.resolve())
        shutil.rmtree(self.__staging_dir, ignore_errors=True)
        if self.__staging_dir.exists():
            LOGGER.warning("Couldn't remove %s, which contains the reports replaced by this run: it can be deleted", self.__staging_dir.resolve())
        return result

    # Removes the staging directory and the reports in it, after a failure: the output directory is as it was before the run. Nothing to do
    # after publish().
    def discard(self) -> None:
        if self.__is_published:
            return
        if self.__has_unrestored_files:
            LOGGER.error("The files that couldn't be moved back are in %s", self.__staging_dir.resolve())
            return
        shutil.rmtree(self.__staging_dir, ignore_errors=True)
        LOGGER.error("No report was written: the output directory %s is as it was before this run", self.__output_dir.resolve())

    @staticmethod
    def __move(source: Path, destination: Path, moves: List[_Move]) -> _Move:
        os.replace(source, destination)
        moves.append(_Move(source, destination))
        return moves[-1]

    def __undo(self, moves: List[_Move]) -> None:
        for move in reversed(moves):
            try:
                os.replace(move.destination, move.source)
            except OSError as exc:
                self.__has_unrestored_files = True
                LOGGER.error("Couldn't move %s back to %s: %s", move.destination.resolve(), move.source.resolve(), exc)


# The lock of an output directory, which a run holds while it moves its reports there (see StagedOutput.publish()), so that runs that use
# the same output directory move their reports one at a time. Without it, two runs could choose the same name for the opening allocation report
# of an earlier run (see _get_kept_file_path()), and the second run would then overwrite it with the report of the first. With it, the
# second run waits, then sees the files of the first run and chooses another name: e.g. the earlier report, the report of the first run and
# the report of the second run are all in the output directory.
# - It's a lock of the operating system on the file .rp2_publish.lock in the output directory, which the system releases when the run ends,
#   even if it's killed: a run that ends abruptly doesn't block the next ones. The empty file stays in the output directory: removing it
#   while another run waits to lock it could let a third run lock a new file with the same name at the same time.
# - A run waits for at most _LOCK_TIMEOUT seconds: then it stops with an error, without moving any file.
# - Runs of different users can share the output directory. The user of the first run owns the file, and the others can usually only read it
#   (mode 0644): then they open it for reading, which is enough to lock it.
# - If the file can't be locked (e.g. some network drives don't support locks) or opened, the run warns and moves its reports without the
#   lock: the lock only protects the kept reports from a run at the same time, so it's no reason to lose the reports of this run.
class _OutputDirectoryLock:
    def __init__(self, output_dir: Path) -> None:
        self.__output_dir: Path = output_dir
        self.__path: Path = output_dir / _LOCK_FILE_NAME
        self.__file_descriptor: Optional[int] = None

    def __enter__(self) -> "_OutputDirectoryLock":
        try:
            file_descriptor: int = self.__open()
        except OSError as exc:
            self.__warn(exc)
            return self
        deadline: float = time.monotonic() + _LOCK_TIMEOUT
        is_waiting: bool = False
        try:
            while not _try_lock(file_descriptor):
                if time.monotonic() >= deadline:
                    raise RP2RuntimeError(
                        f"Another run of RP2 is still moving its reports into {self.__output_dir.resolve()} after {_LOCK_TIMEOUT:g} seconds: the "
                        "reports of this run weren't moved there. Run RP2 again when the other run is done"
                    )
                if not is_waiting:
                    LOGGER.info("Waiting for another run of RP2 to finish moving its reports into %s", self.__output_dir.resolve())
                    is_waiting = True
                time.sleep(_LOCK_RETRY_INTERVAL)
        except OSError as exc:
            os.close(file_descriptor)
            self.__warn(exc)
            return self
        except BaseException:
            os.close(file_descriptor)
            raise
        self.__file_descriptor = file_descriptor
        return self

    def __exit__(self, exc_type: Optional[Type[BaseException]], exc_value: Optional[BaseException], traceback: Optional[TracebackType]) -> None:
        if self.__file_descriptor is None:
            return
        try:
            _unlock(self.__file_descriptor)
        finally:
            os.close(self.__file_descriptor)
            self.__file_descriptor = None

    # Opens the file, and creates it in the first run. Example: RP2 runs as root (e.g. in a container), then as Bob, who can only read the file
    # that root created. Before, Bob's run stopped here with a PermissionError, after it had computed and written all its reports.
    def __open(self) -> int:
        try:
            return os.open(self.__path, os.O_RDWR | os.O_CREAT, 0o666)
        except PermissionError:
            return os.open(self.__path, os.O_RDONLY)

    def __warn(self, error: OSError) -> None:
        LOGGER.warning(
            "Couldn't lock %s (%s): the reports are moved without it, so another run that moves its reports into the same directory at the same "
            "time could overwrite a kept report",
            self.__path.resolve(),
            error,
        )


# Creates a directory in parent, named with the given prefix and 8 random characters (e.g. .rp2_new_reports_1f0c5a7e). It has the permissions
# of any new directory there, unlike the directory of tempfile.mkdtemp(), which only the current user can open. On Windows this decides who
# can open the reports (in recent versions of Python: e.g. from 3.12.4): a file gets its permissions from the directory in which it's
# created, and keeps them when it's moved on the same drive. Example: with mkdtemp(), the user's accountant couldn't open the reports that
# RP2 wrote in a folder that they share.
def _create_directory(parent: Path, prefix: str) -> Path:
    while True:
        path: Path = parent / f"{prefix}{secrets.token_hex(4)}"
        try:
            path.mkdir()
            return path
        except FileExistsError:
            # Another directory has this name: try another one.
            continue


# The name of a kept file: its name with the time it was last written (local time, to the second), and a counter if a file with that name
# exists. Example: fifo_opening_allocation.ods written on December 8th, 2026 at 01:02:03 is kept as
# fifo_opening_allocation_2026-12-08_010203.ods (or fifo_opening_allocation_2026-12-08_010203_1.ods if that exists).
def _get_kept_file_path(path: Path) -> Path:
    stamp: str = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d_%H%M%S")
    result: Path = path.with_name(f"{path.stem}_{stamp}{path.suffix}")
    counter: int = 1
    while result.exists():
        result = path.with_name(f"{path.stem}_{stamp}_{counter}{path.suffix}")
        counter += 1
    return result
