#!/bin/sh
# Build the extension Rust (placement + routing) and the .so Python importable.
set -e
cd "$(dirname "$0")"
cargo build --release
cp target/release/libpcbc_rust.so pcbc_rust.so
echo "OK: rust/pcbc_rust.so"
