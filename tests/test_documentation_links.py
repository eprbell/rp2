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

# Checks of the documentation links that the link checker (lychee, see lychee.toml) doesn't make (R12 of the third review of
# eprbell/rp2#155):
# - PyPI shows README.md and CHANGELOG.md as the description of the package (long_description in setup.cfg), where a relative link leads
#   nowhere: e.g. docs/user_faq.md#how-do-i-use-per-wallet-application. Their links must be absolute:
#   https://github.com/eprbell/rp2/blob/main/docs/user_faq.md#how-do-i-use-per-wallet-application.
# - A link of a Markdown file to a file of this repository, relative or absolute, must name a file that exists and, if it links a heading of
#   a Markdown file, a heading that exists, with its anchor as GitHub writes it (lowercase). For an absolute link the link checker of the CI
#   only checks that GitHub has the page, in the main branch (without the changes of a pull request), and the one of the developers runs
#   offline, so neither checks the heading: e.g. README.md linked docs/user_faq.md#hhow-to-handle-fee-only-defi-transactions, which is no
#   heading. And the link checker accepts a heading with different case: e.g. #Spain for the heading "### Spain", whose anchor is spain.

import configparser
import re
import unittest
from pathlib import Path
from typing import Dict, List, Optional, Set

ROOT_PATH: Path = Path(__file__).parent.parent

# The target of a Markdown link or image: e.g. docs/input_files.md#timestamps in [timestamps](docs/input_files.md#timestamps).
_LINK: re.Pattern[str] = re.compile(r"\]\(([^)\s]+)\)")
# A link with a scheme (https:, mailto:, ...): the others are relative.
_ABSOLUTE_LINK: re.Pattern[str] = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
# A link to a file or directory of this repository, in the main branch, and its heading if any.
_REPOSITORY_LINK: re.Pattern[str] = re.compile(r"^https://github\.com/eprbell/rp2/(?:blob|tree)/main/([^#?]*)(?:#(.*))?$")
_HEADING: re.Pattern[str] = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$")


# The lines of a Markdown text outside its code blocks (``` ... ```), where # starts no heading and (...) no link.
def _get_text_lines(markdown: str) -> List[str]:
    result: List[str] = []
    in_code_block: bool = False
    for line in markdown.splitlines():
        if line.lstrip().startswith("```"):
            in_code_block = not in_code_block
        elif not in_code_block:
            result.append(line)
    return result


# The anchors that GitHub gives to the headings of a Markdown file: the text of the heading, lowercase, without punctuation, with - for
# each space, and -1, -2, ... for the second, third, ... heading with the same anchor. Examples: "### **IN**-Transaction Table Format" is
# in-transaction-table-format and "### How Do I Use Per-Wallet Application?" is how-do-i-use-per-wallet-application.
def _get_anchors(markdown: str) -> Set[str]:
    result: Set[str] = set()
    counts: Dict[str, int] = {}
    for line in _get_text_lines(markdown):
        match: Optional[re.Match[str]] = _HEADING.match(line)
        if match is None:
            continue
        text: str = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", match.group(1))
        text = re.sub(r"<[^>]+>", "", text)
        anchor: str = re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")
        count: int = counts.get(anchor, 0)
        counts[anchor] = count + 1
        result.add(anchor if count == 0 else f"{anchor}-{count}")
    return result


def _get_links(path: Path) -> List[str]:
    result: List[str] = []
    for line in _get_text_lines(path.read_text(encoding="utf-8")):
        for match in _LINK.finditer(line):
            result.append(match.group(1))
    return result


# The files of the long description of the package (setup.cfg): e.g. "file: README.md, CHANGELOG.md".
def _get_long_description_files() -> List[str]:
    setup: configparser.ConfigParser = configparser.ConfigParser()
    setup.read(ROOT_PATH / "setup.cfg", encoding="utf-8")
    value: str = setup.get("metadata", "long_description")
    if not value.startswith("file:"):
        return []
    return [name.strip() for name in value[len("file:") :].split(",")]


def _get_markdown_files() -> List[Path]:
    return sorted(ROOT_PATH.glob("*.md")) + sorted((ROOT_PATH / "docs").rglob("*.md"))


# The problem of a link of the given Markdown file to a file of this repository, or None (also for a link elsewhere): the file doesn't exist,
# or it's a Markdown file without the heading. Examples: "no heading hhow-to-handle-fee-only-defi-transactions in docs/user_faq.md" for
# https://github.com/eprbell/rp2/blob/main/docs/user_faq.md#hhow-to-handle-fee-only-defi-transactions, and "no heading Spain in
# docs/supported_countries.md" for #Spain in docs/supported_countries.md.
def _get_link_problem(source: Path, link: str) -> Optional[str]:
    target: Path
    heading: Optional[str]
    match: Optional[re.Match[str]] = _REPOSITORY_LINK.match(link)
    if match is not None:
        target = ROOT_PATH / match.group(1)
        heading = match.group(2)
    elif _ABSOLUTE_LINK.match(link):
        return None
    else:
        path, _, fragment = link.partition("#")
        target = source.parent / path if path else source
        heading = fragment
    if not target.exists():
        return f"no file {link.partition('#')[0]}"
    name: str = target.resolve().relative_to(ROOT_PATH.resolve()).as_posix()
    if heading and target.suffix == ".md" and heading not in _get_anchors(target.read_text(encoding="utf-8")):
        return f"no heading {heading} in {name}"
    return None


class TestDocumentationLinks(unittest.TestCase):
    def test_anchors(self) -> None:
        markdown: str = (
            "# Title\n"
            "### **IN**-Transaction Table Format\n"
            "### How Do I Use Per-Wallet Application?\n"
            "### Tax Report US: Advisor-Friendly Report\n"
            "### `rp2_full_report` and [links](https://example.com)\n"
            "## Notes\n"
            "```\n"
            "# not a heading\n"
            "```\n"
            "## Notes\n"
        )
        expected: Set[str] = {
            "title",
            "in-transaction-table-format",
            "how-do-i-use-per-wallet-application",
            "tax-report-us-advisor-friendly-report",
            "rp2_full_report-and-links",
            "notes",
            "notes-1",
        }
        self.assertEqual(_get_anchors(markdown), expected)

    def test_link_problems(self) -> None:
        source: Path = ROOT_PATH / "docs" / "supported_countries.md"
        self.assertIsNone(_get_link_problem(source, "https://github.com/eprbell/rp2/blob/main/docs/user_faq.md#how-to-handle-airdrops"))
        self.assertIsNone(_get_link_problem(source, "https://github.com/eprbell/rp2/tree/main/tests/"))
        self.assertIsNone(_get_link_problem(source, "https://github.com/eprbell/rp2/issues/135"))
        self.assertIsNone(_get_link_problem(source, "user_faq.md#how-to-handle-airdrops"))
        self.assertIsNone(_get_link_problem(source, "#spain"))
        self.assertEqual(
            _get_link_problem(source, "https://github.com/eprbell/rp2/blob/main/docs/user_faq.md#hhow-to-handle-fee-only-defi-transactions"),
            "no heading hhow-to-handle-fee-only-defi-transactions in docs/user_faq.md",
        )
        self.assertEqual(_get_link_problem(source, "#Spain"), "no heading Spain in docs/supported_countries.md")
        self.assertEqual(
            _get_link_problem(source, "https://github.com/eprbell/rp2/blob/main/docs/missing.md"),
            "no file https://github.com/eprbell/rp2/blob/main/docs/missing.md",
        )
        self.assertEqual(_get_link_problem(source, "missing.md"), "no file missing.md")

    def test_long_description_links_are_absolute(self) -> None:
        file_names: List[str] = _get_long_description_files()
        expected: List[str] = ["README.md", "CHANGELOG.md"]
        self.assertEqual(file_names, expected)
        for file_name in file_names:
            with self.subTest(file=file_name):
                relative_links: List[str] = [link for link in _get_links(ROOT_PATH / file_name) if not _ABSOLUTE_LINK.match(link)]
                self.assertFalse(relative_links, "relative links, which don't work on PyPI: use https://github.com/eprbell/rp2/blob/main/...")

    def test_links_name_existing_files_and_headings(self) -> None:
        for path in _get_markdown_files():
            with self.subTest(file=path.name):
                problems: List[str] = []
                for link in _get_links(path):
                    problem: Optional[str] = _get_link_problem(path, link)
                    if problem is not None:
                        problems.append(f"{link}: {problem}")
                self.assertFalse(problems)


if __name__ == "__main__":
    unittest.main()
