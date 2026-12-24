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

# The authoring metadata of an ODS template: what LibreOffice and ezodf save in the file about where, when and how it was edited, which says
# nothing about the reports. It's the metadata of meta.xml (e.g. the editing time and cycles, the dates and the generator, which names the
# program that saved the file and, for ezodf, the Python build), the printer settings of settings.xml (the name of the printer, e.g.
# Photosmart 7520 series, and the settings of its driver) and the thumbnail (a preview of the first sheet). A report copies the printer
# settings and the thumbnail of its template.
# REPORTS-7 of the third review of eprbell/rp2#155: the opening allocation template, a copy of the Open Positions template, had the printer,
# the editing time and cycles and the thumbnail of that template (a preview of the Open Positions template), and the generator string of the
# Python build that saved it.
# Usage: python tests/template_metadata.py TEMPLATE... lists the authoring metadata of each template, and with --clean removes it first. The
# sheets, formulas and styles (content.xml and styles.xml) don't change. LibreOffice saves the metadata again when it saves a file: clean a
# new or edited template before committing it.

import argparse
import os
import re
import zipfile
from pathlib import Path
from typing import List, Tuple
from xml.etree import ElementTree

_CONFIG_NAMESPACE: str = "urn:oasis:names:tc:opendocument:xmlns:config:1.0"
_OFFICE_NAMESPACE: str = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"

_META: str = "meta.xml"
_SETTINGS: str = "settings.xml"
_MANIFEST: str = "META-INF/manifest.xml"
_THUMBNAIL: str = "Thumbnails/thumbnail.png"

# The printer settings of settings.xml: the name of the printer, the settings of its driver (binary data, which also has the name) and
# whether the paper size comes from them.
_PRINTER_SETTINGS: Tuple[str, ...] = ("PrinterName", "PrinterSetup", "PrinterPaperFromSetup")
_PRINTER_SETTING: re.Pattern[str] = re.compile(
    r'<config:config-item config:name="(?:' + "|".join(_PRINTER_SETTINGS) + r')"[^>]*?(?:/>|>[^<]*</config:config-item>)'
)
# The content of the meta element of meta.xml.
_META_CONTENT: re.Pattern[str] = re.compile(r"<office:meta>.*?</office:meta>", re.DOTALL)
# The entry of the thumbnail in the manifest.
_THUMBNAIL_ENTRY: re.Pattern[str] = re.compile(r'\s*<manifest:file-entry\b[^>]*\bmanifest:full-path="' + re.escape(_THUMBNAIL) + r'"[^>]*/>')


# The name of an element without its namespace: e.g. editing-cycles for {urn:...:meta:1.0}editing-cycles.
def _get_local_name(tag: str) -> str:
    return tag.split("}")[-1]


# The authoring metadata of an ODS file, one description per item (empty if it has none): e.g. "meta.xml: editing-cycles 172",
# "settings.xml: PrinterName Photosmart 7520 series" and "Thumbnails/thumbnail.png".
def get_authoring_metadata(path: Path) -> List[str]:
    result: List[str] = []
    with zipfile.ZipFile(path) as ods_file:
        names: List[str] = ods_file.namelist()
        meta: ElementTree.Element = ElementTree.fromstring(ods_file.read(_META))
        settings: ElementTree.Element = ElementTree.fromstring(ods_file.read(_SETTINGS)) if _SETTINGS in names else ElementTree.Element("none")
    office_meta = meta.find(f"{{{_OFFICE_NAMESPACE}}}meta")
    if office_meta is not None:
        for element in office_meta:
            attributes: str = " ".join(f"{_get_local_name(name)}={value}" for name, value in element.attrib.items())
            result.append(f"{_META}: {_get_local_name(element.tag)} {element.text or attributes}".rstrip())
    for item in settings.iter(f"{{{_CONFIG_NAMESPACE}}}config-item"):
        name: str = item.get(f"{{{_CONFIG_NAMESPACE}}}name", "")
        if name in _PRINTER_SETTINGS:
            result.append(f"{_SETTINGS}: {name} {(item.text or '')[:40]}".rstrip())
    if _THUMBNAIL in names:
        result.append(_THUMBNAIL)
    return result


# The order of the files of an ODS file: the mimetype first, then the others in their order (sorted() keeps the order of equal keys).
def _is_after_mimetype(entry: Tuple[zipfile.ZipInfo, bytes]) -> bool:
    return entry[0].filename != "mimetype"


# Removes the authoring metadata of an ODS file (see get_authoring_metadata()): meta.xml keeps an empty meta element, settings.xml loses
# the printer settings, and the thumbnail and its manifest entry go. The other files don't change, and the mimetype stays the first file,
# uncompressed, as ODF requires.
def remove_authoring_metadata(path: Path) -> None:
    with zipfile.ZipFile(path) as ods_file:
        entries: List[Tuple[zipfile.ZipInfo, bytes]] = [(info, ods_file.read(info)) for info in ods_file.infolist()]
    temporary_path: Path = path.with_name(f".{path.name}.tmp")
    with zipfile.ZipFile(temporary_path, "w") as cleaned_file:
        for info, data in sorted(entries, key=_is_after_mimetype):
            if info.filename == _THUMBNAIL:
                continue
            if info.filename == _META:
                data = _META_CONTENT.sub("<office:meta/>", data.decode("utf-8")).encode("utf-8")
            elif info.filename == _SETTINGS:
                data = _PRINTER_SETTING.sub("", data.decode("utf-8")).encode("utf-8")
            elif info.filename == _MANIFEST:
                data = _THUMBNAIL_ENTRY.sub("", data.decode("utf-8")).encode("utf-8")
            cleaned_file.writestr(info, data)
    remaining: List[str] = get_authoring_metadata(temporary_path)
    if remaining:
        os.remove(temporary_path)
        raise ValueError(f"{path}: authoring metadata that this script can't remove: {', '.join(remaining)}")
    os.replace(temporary_path, path)


class _Arguments(argparse.Namespace):
    clean: bool
    templates: List[Path]


def main() -> None:
    parser = argparse.ArgumentParser(description="Lists the authoring metadata of ODS templates (see template_metadata.py), or removes it.")
    parser.add_argument("--clean", action="store_true", help="remove the metadata first (the sheets, formulas and styles don't change)")
    parser.add_argument("templates", nargs="+", type=Path, help="ODS templates")
    arguments: _Arguments = parser.parse_args(namespace=_Arguments())
    for template in arguments.templates:
        if arguments.clean:
            remove_authoring_metadata(template)
        metadata: List[str] = get_authoring_metadata(template)
        print(f"{template}: {len(metadata)} authoring metadata items")
        for item in metadata:
            print(f"  {item}")


if __name__ == "__main__":
    main()
