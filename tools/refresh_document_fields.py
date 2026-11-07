"""Refresh Word fields with isolated bundled LibreOffice Basic, without UI state.

The temporary macro is authored here and explicitly invoked in a task-specific
profile. It does not alter the user's LibreOffice settings or macro policy.
"""

import argparse
import subprocess
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZipFile

from lxml import etree

SOFFICE = Path(__file__).with_name("soffice_bundled_container")


def preserve_sequence_names(source: Path, destination: Path) -> int:
    """LO7.3 keeps cached values but drops SEQ names; restore native Word codes."""
    namespace = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with ZipFile(source) as original, ZipFile(destination) as converted:
        original_xml = etree.fromstring(original.read("word/document.xml"))
        converted_xml = etree.fromstring(converted.read("word/document.xml"))
        original_codes = [
            e
            for e in original_xml.findall(".//w:instrText", namespace)
            if (e.text or "").strip().startswith("SEQ ")
        ]
        converted_codes = [
            e
            for e in converted_xml.findall(".//w:instrText", namespace)
            if (e.text or "").strip().startswith("SEQ ")
        ]
        if len(original_codes) != len(converted_codes):
            raise RuntimeError("Field refresh changed sequence field count")
        for src, dst in zip(original_codes, converted_codes, strict=True):
            dst.text = src.text
        temporary = destination.with_suffix(".sequence-preserved.tmp.docx")
        with ZipFile(temporary, "w") as repaired:
            for info in converted.infolist():
                repaired.writestr(
                    info,
                    etree.tostring(
                        converted_xml, xml_declaration=True, encoding="UTF-8", standalone=True
                    )
                    if info.filename == "word/document.xml"
                    else converted.read(info.filename),
                )
    temporary.replace(destination)
    return len(original_codes)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--soffice", type=Path, default=SOFFICE)
    parser.add_argument("--build", type=Path, default=Path("reports/qa/field_refresh"))
    args = parser.parse_args()
    source, destination, build = [p.resolve() for p in (args.source, args.destination, args.build)]
    if destination.exists():
        raise SystemExit("Field refresh destination must be a new file")
    profile = build / "profile"
    # A new LO profile initializes its Standard library on first launch. Do
    # that before writing our isolated macro so initialization cannot replace it.
    if not (profile / "user/registrymodifications.xcu").is_file():
        profile.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                str(args.soffice),
                f"-env:UserInstallation={profile.as_uri()}",
                "--headless",
                "--terminate_after_init",
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
    standard = profile / "user/basic/Standard"
    standard.mkdir(parents=True, exist_ok=True)
    destination.parent.mkdir(parents=True, exist_ok=True)
    libraries = '<library:libraries xmlns:library="http://openoffice.org/2000/library" xmlns:xlink="http://www.w3.org/1999/xlink"><library:library library:name="Standard" library:link="false"/></library:libraries>'
    (profile / "user/basic/script.xlc").write_text(libraries)
    library = '<library:library xmlns:library="http://openoffice.org/2000/library" library:name="Standard" library:readonly="false" library:passwordprotected="false"><library:element library:name="Module1"/></library:library>'
    (standard / "script.xlb").write_text(library)
    receipt = build / "refresh_receipt.txt"
    macro = f'''Sub Main
On Error GoTo Failed
Dim props(0) As New com.sun.star.beans.PropertyValue
props(0).Name = "Hidden"
props(0).Value = True
doc = StarDesktop.loadComponentFromURL("{source.as_uri()}", "_blank", 0, props())
indexes = doc.getDocumentIndexes()
If indexes.getCount() = 0 Then
 searcher = doc.createSearchDescriptor()
 searcher.SearchString = "[[AUTO_TOC]]"
 marker = doc.findFirst(searcher)
 If IsNull(marker) Then Error 5
 marker.String = ""
 toc = doc.createInstance("com.sun.star.text.ContentIndex")
 toc.CreateFromOutline = True
 toc.Level = 3
 toc.Title = ""
 doc.Text.insertTextContent(marker, toc, False)
 indexes = doc.getDocumentIndexes()
End If
For i = 0 To indexes.getCount() - 1
 indexes.getByIndex(i).update()
Next i
doc.refresh()
For i = 0 To indexes.getCount() - 1
 indexes.getByIndex(i).update()
Next i
Dim storeProps(0) As New com.sun.star.beans.PropertyValue
storeProps(0).Name = "FilterName"
storeProps(0).Value = "Office Open XML Text"
doc.storeAsURL("{destination.as_uri()}", storeProps())
Open "{receipt}" For Output As #1
Print #1, "success indexes=" & indexes.getCount()
Close #1
doc.close(True)
StarDesktop.terminate()
Exit Sub
Failed:
Open "{receipt}" For Output As #1
Print #1, "error=" & Err & " " & Error$
Close #1
StarDesktop.terminate()
End Sub
'''
    module = (
        '<script:module xmlns:script="http://openoffice.org/2000/script" script:name="Module1" script:language="StarBasic">'
        + escape(macro)
        + "</script:module>"
    )
    (standard / "Module1.xba").write_text(module, encoding="utf-8")
    result = subprocess.run(
        [
            str(args.soffice),
            f"-env:UserInstallation={profile.as_uri()}",
            "--headless",
            "--norestore",
            "--nodefault",
            "macro:///Standard.Module1.Main()",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    print(result.stdout)
    print(result.stderr)
    print(receipt.read_text() if receipt.exists() else "No macro receipt")
    if (
        result.returncode
        or not destination.is_file()
        or not receipt.exists()
        or not receipt.read_text().startswith("success")
    ):
        raise SystemExit("Field refresh failed; source preserved")
    count = preserve_sequence_names(source, destination)
    with receipt.open("a", encoding="utf-8") as handle:
        handle.write(f"native_Word_SEQ_names_preserved={count}\n")


if __name__ == "__main__":
    main()
