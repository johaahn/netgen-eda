#!/bin/sh
# Build and publish pcbc to PyPI.
# Requires: the Rust extension built (cd rust && ./build.sh), python3 -m build, twine.
set -e
cd "$(dirname "$0")"
cd rust && ./build.sh && cd ..
cp pcbc_rust.so pcbc/pcbc_rust.so   # bundle the extension into the wheel
rm -rf build dist *.egg-info
python3 -m build
python3 -m twine upload dist/*
