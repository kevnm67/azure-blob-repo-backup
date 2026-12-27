#!/usr/bin/env bash
set -euo pipefail

.venv/bin/ruff check .
.venv/bin/ruff format --check .
shopt -s nullglob
shellcheck scripts/ci/*.sh release-notes/*.sh
