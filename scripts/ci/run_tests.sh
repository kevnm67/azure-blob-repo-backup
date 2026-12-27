#!/usr/bin/env bash
# Unit and integration tests. Integration needs azcopy on PATH and AZURITE_BLOB_ENDPOINT.
set -euo pipefail

if [[ -n "${CI:-}" ]]; then
  # In CI a silent skip of the integration tests would hide a broken upload.
  command -v azcopy >/dev/null || { echo "azcopy is not on PATH" >&2; exit 1; }
  [[ -n "${AZURITE_BLOB_ENDPOINT:-}" ]] || { echo "AZURITE_BLOB_ENDPOINT is not set" >&2; exit 1; }
  for _ in $(seq 30); do
    curl -s -o /dev/null "$AZURITE_BLOB_ENDPOINT" && break
    sleep 1
  done
fi

mkdir -p test-results
.venv/bin/pytest --cov --cov-report=term-missing --cov-report=lcov:coverage.lcov \
  --junitxml=test-results/pytest.xml
