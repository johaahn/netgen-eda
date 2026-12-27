#!/bin/sh
# Build and publish pcbc to PyPI with maturin (wheels manylinux/macOS + sdist).
# Requires: maturin, twine (or use: maturin publish).
# Usage: ./publish.sh            # PyPI
#        REPOSITORY=testpypi ./publish.sh   # TestPyPI
set -e
cd "$(dirname "$0")"
pip install maturin
rm -rf target/wheels
maturin build --release
maturin sdist
if [ "$REPOSITORY" = "testpypi" ]; then
    maturin publish --repository testpypi
else
    maturin publish
fi
