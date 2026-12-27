#!/usr/bin/env bash
# Install the hash-pinned development dependencies into .venv.
set -euo pipefail

python3 -m venv .venv
.venv/bin/pip install --quiet --require-hashes -r requirements-dev.txt
