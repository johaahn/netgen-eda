#!/bin/sh
# Build l'extension Rust (placement + routage) et la .so Python importable.
set -e
cd "$(dirname "$0")"
cargo build --release
cp target/release/libnetgen_rust.so netgen_rust.so
echo "OK: rust/netgen_rust.so"
