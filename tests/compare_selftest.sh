#!/bin/bash
# Compare le selftest oracle (vendor C++) et le selftest Rust ligne par ligne.
set -e
cd "$(dirname "$0")/.."
./vendor/kicad-pns/build/pns_selftest > /tmp/selftest_oracle.txt
(cd rust && SSL_CERT_FILE=${SSL_CERT_FILE:-/tmp/sandbox-proxy/sandbox-proxy-ca-bundle.crt} CARGO_HTTP_CAINFO=${CARGO_HTTP_CAINFO:-/tmp/sandbox-proxy/sandbox-proxy-ca-bundle.crt} cargo test --release selftest_print -- --nocapture 2>/dev/null | sed -n '/^seg_intersect=/,$p' | grep -E '^[a-z0-9_]+=' > /tmp/selftest_rust.txt)
if diff -u <(sort /tmp/selftest_oracle.txt) <(sort /tmp/selftest_rust.txt); then
  echo "SELFTEST OK: oracle == rust"
else
  echo "SELFTEST DIFF"; exit 1
fi
