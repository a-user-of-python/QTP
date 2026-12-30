#!/usr/bin/env python3
"""Crude Swift sanity check for hosts without a Swift toolchain.

This is NOT a compiler and does not prove the Swift builds. It only
checks, per .swift file under utm-import/:
  - delimiters (), {}, [] balance outside strings/comments
  - Sources/ files import Foundation and nothing else
  - no tab characters
  - the public entry points the README promises exist

Run `swift test` in utm-import/ on a host with a toolchain for the
real check. The Python mirror suite is what actually executes the
import rules on toolchain-less hosts.
"""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
REQUIRED_SYMBOLS = {
    "Sources/QTPUTMImport/QTPPackParser.swift":
        ["enum QTPPackParser", "func parse", "QTPImportError"],
    "Sources/QTPUTMImport/QTPUTMImporter.swift":
        ["enum QTPUTMImporter", "func importPack", "UTMConfigValues",
         "QTPThermalProfile", "QTPImportOptions"],
    "Sources/QTPUTMImport/QTPPack.swift":
        ["struct QTPPack", "struct QTPConfig",
         "struct QTPDriverRequirement"],
}


def strip_strings_and_comments(text):
    out = []
    i = 0
    while i < len(text):
        if text.startswith("//", i):
            j = text.find("\n", i)
            i = len(text) if j == -1 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i)
            i = len(text) if j == -1 else j + 2
        elif text.startswith('"""', i):
            j = text.find('"""', i + 3)
            i = len(text) if j == -1 else j + 3
            out.append('""')
        elif text[i] == '"':
            i += 1
            while i < len(text) and text[i] != '"':
                # Skip escapes and \(...) interpolation crudely: the
                # interpolation's delimiters are balanced in valid
                # code, but skipping to the closing quote can jump
                # over a quote inside interpolation. Our sources do
                # not nest quotes inside interpolations.
                i += 2 if text[i] == "\\" else 1
            i += 1
            out.append('""')
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def check_file(path, rel):
    problems = []
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if "\t" in text:
        problems.append("contains tab characters")
    stripped = strip_strings_and_comments(text)
    pairs = {")": "(", "}": "{", "]": "["}
    stack = []
    for ch in stripped:
        if ch in "({[":
            stack.append(ch)
        elif ch in pairs:
            if not stack or stack.pop() != pairs[ch]:
                problems.append(f"unbalanced delimiter {ch!r}")
                break
    if stack:
        problems.append(f"unclosed delimiters: {''.join(stack)}")
    if rel.startswith("Sources/"):
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("import ") and line != "import Foundation":
                problems.append(f"non-Foundation import: {line}")
    for symbol in REQUIRED_SYMBOLS.get(rel, []):
        if symbol not in text:
            problems.append(f"missing required symbol: {symbol}")
    return problems


def main():
    failures = 0
    checked = 0
    for dirpath, _dirs, files in os.walk(ROOT):
        for name in sorted(files):
            if not name.endswith(".swift"):
                continue
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, ROOT)
            checked += 1
            problems = check_file(path, rel)
            if problems:
                failures += 1
                for problem in problems:
                    print(f"FAIL {rel}: {problem}")
            else:
                print(f"ok   {rel}")
    print(f"{checked} Swift files checked, {failures} failing "
          f"(sanity check only, not a compile)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
