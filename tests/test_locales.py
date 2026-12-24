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

# The message catalogs (src/rp2/locales) must keep up with the code (C20 of the third review of eprbell/rp2#155): when a string in _() is
# added or changed, messages.pot and the catalog of each language must be updated and compiled (see "Localization" in README.dev.md).
# Otherwise no language can translate the string, and the reports show it in English even where the catalog has a translation for it.
# Example: "row {} of the {} input sheet", added by C14, was in no catalog, so the Spanish full report named a transaction without unique id
# "row 3 of the B1 input sheet" instead of "fila 3 de la hoja de entrada B1". A string with an empty translation in a catalog is written in
# English: that's allowed (e.g. the strings of the opening allocation report, which only the US generates, with an English template), but the
# compiled catalog (messages.mo) must have the translations of its source (messages.po), since reports read the compiled one.

import unittest
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Union

from babel.messages.catalog import Catalog, Message
from babel.messages.extract import extract_from_dir
from babel.messages.mofile import read_mo
from babel.messages.pofile import read_po

CODE_PATH: Path = Path(__file__).parent.parent / "src" / "rp2"
LOCALES_PATH: Path = CODE_PATH / "locales"
TEMPLATE_PATH: Path = LOCALES_PATH / "messages.pot"


# The id of a message: its text, or the singular text of a message with plural forms (none in RP2 so far).
def _get_id(message_id: Union[str, Sequence[Optional[str]]]) -> str:
    if isinstance(message_id, str):
        return message_id
    singular: Optional[str] = message_id[0]
    return singular if singular is not None else ""


# The strings that the code translates: the arguments of _() in src/rp2 (see localization.py), as pybabel extract finds them. Example:
# "row {} of the {} input sheet", in abstract_ods_generator.py.
def _get_code_strings() -> Set[str]:
    result: Set[str] = set()
    for _file_name, _line_number, message_id, _comments, _context in extract_from_dir(str(CODE_PATH)):
        result.add(_get_id(message_id))
    return result


def _read_po(path: Path) -> Catalog:
    with open(path, "rb") as po_file:
        return read_po(po_file)


def _get_strings(catalog: Catalog) -> Set[str]:
    message: Message
    return {_get_id(message.id) for message in catalog if message.id}


# The translations of a catalog, as the compiled catalog has them: pybabel compile leaves out the strings without a translation and the fuzzy
# ones (see "Localization" in README.dev.md).
def _get_translations(catalog: Catalog, include_fuzzy: bool = False) -> Dict[str, str]:
    result: Dict[str, str] = {}
    message: Message
    for message in catalog:
        if message.id and message.string and (include_fuzzy or not message.fuzzy):
            result[_get_id(message.id)] = _get_id(message.string)
    return result


def _get_languages() -> List[str]:
    return sorted(path.name for path in LOCALES_PATH.iterdir() if (path / "LC_MESSAGES" / "messages.po").exists())


class TestLocales(unittest.TestCase):
    def test_languages(self) -> None:
        # The catalogs that the other tests check: if a language directory has no messages.po, it isn't checked.
        expected: List[str] = ["en", "en_IE", "es", "ja", "kl"]
        self.assertEqual(_get_languages(), expected)

    def test_template_has_the_strings_of_the_code(self) -> None:
        code_strings: Set[str] = _get_code_strings()
        template_strings: Set[str] = _get_strings(_read_po(TEMPLATE_PATH))
        self.assertIn("row {} of the {} input sheet", code_strings)
        missing: List[str] = sorted(code_strings - template_strings)
        self.assertFalse(missing, "strings of the code that messages.pot lacks: run pybabel extract")
        obsolete: List[str] = sorted(template_strings - code_strings)
        self.assertFalse(obsolete, "strings of messages.pot that the code doesn't have: run pybabel extract")

    def test_catalogs_have_the_strings_of_the_template(self) -> None:
        template_strings: Set[str] = _get_strings(_read_po(TEMPLATE_PATH))
        for language in _get_languages():
            with self.subTest(language=language):
                catalog: Catalog = _read_po(LOCALES_PATH / language / "LC_MESSAGES" / "messages.po")
                catalog_strings: Set[str] = _get_strings(catalog)
                missing: List[str] = sorted(template_strings - catalog_strings)
                self.assertFalse(missing, "strings that the catalog lacks: run pybabel update")
                obsolete: List[str] = sorted(catalog_strings - template_strings)
                self.assertFalse(obsolete, "strings that the template doesn't have: run pybabel update")
                # A fuzzy translation isn't used: it must be checked and its fuzzy flag removed, or the translation removed.
                fuzzy: List[str] = sorted(set(_get_translations(catalog, include_fuzzy=True)) - set(_get_translations(catalog)))
                self.assertFalse(fuzzy, "fuzzy translations")

    def test_compiled_catalogs_have_the_translations(self) -> None:
        for language in _get_languages():
            with self.subTest(language=language):
                messages_path: Path = LOCALES_PATH / language / "LC_MESSAGES"
                with open(messages_path / "messages.mo", "rb") as mo_file:
                    compiled: Catalog = read_mo(mo_file)
                compiled_translations: Dict[str, str] = _get_translations(compiled)
                translations: Dict[str, str] = _get_translations(_read_po(messages_path / "messages.po"))
                # The strings whose translation differs, is missing or is left over in messages.mo.
                differences: List[str] = sorted(
                    message_id
                    for message_id in compiled_translations.keys() | translations.keys()
                    if compiled_translations.get(message_id) != translations.get(message_id)
                )
                self.assertFalse(differences, "translations of messages.po that messages.mo doesn't have: run pybabel compile")

    def test_spanish_names_of_transactions(self) -> None:
        # The texts with which the Spanish reports name a transaction without unique id (see AbstractODSGenerator._get_transaction_name_texts()).
        translations: Dict[str, str] = _get_translations(_read_po(LOCALES_PATH / "es" / "LC_MESSAGES" / "messages.po"))
        self.assertEqual(translations["row {} of the {} input sheet"].format(3, "B1"), "fila 3 de la hoja de entrada B1")
        self.assertEqual(translations["crypto fee of {}"].format("i1"), "comisión en criptomoneda de i1")
        self.assertEqual(translations["{} of the transfer in {}"].format(-1, "t1"), "-1 de la transferencia en t1")
        self.assertEqual(translations["{} of the lot in {}"].format(-5, "i1"), "-5 del lote en i1")
        self.assertEqual(translations["lost"], "pérdida")


if __name__ == "__main__":
    unittest.main()
