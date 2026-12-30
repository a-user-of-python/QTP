#!/bin/sh
# Run everything this host can run for utm-import, and say plainly
# what it could not. The Python mirror executes the import rules;
# the Swift sanity check is not a compile. `swift test` runs only
# when a real Swift toolchain is present.
set -eu
cd "$(dirname "$0")"

echo "== Python mirror tests =="
python3 -m unittest discover -s python_mirror

echo "== Swift sanity check (not a compile) =="
python3 tools/check_swift.py

if command -v swift >/dev/null 2>&1; then
    echo "== swift test =="
    swift test
else
    echo "== swift test SKIPPED: no Swift toolchain on this host =="
    echo "   Swift sources are uncompiled here; run 'swift test' in"
    echo "   utm-import/ on an Apple host for the real Swift gate."
fi
