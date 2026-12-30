#!/bin/sh
# Host tests for generator-core. The Python mirror is the always-runnable
# gate; Swift tests run too when a Swift toolchain is present.
set -eu
cd "$(dirname "$0")"
python3 -m unittest discover -s python -v
if command -v swift >/dev/null 2>&1; then
    swift test
else
    echo "note: no Swift toolchain on this host; Swift tests not run" >&2
fi
