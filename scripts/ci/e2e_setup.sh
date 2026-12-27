#!/usr/bin/env bash
# Start Azurite and create the e2e container; writes sas=... to GITHUB_OUTPUT.
set -euo pipefail

IMAGE="mcr.microsoft.com/azure-storage/azurite@sha256:c26024d62bf4a5b88a40968afd217234c00e1fc9a4790dc6105d1ca7979f6eec"

docker run -d --name azurite -p 127.0.0.1:10000:10000 "$IMAGE" \
  azurite-blob --blobHost 0.0.0.0 --skipApiVersionCheck >/dev/null
python3 "$(dirname "$0")/e2e.py" setup
