#!/usr/bin/env bash
# Install the pinned azcopy (linux amd64) into ~/.local/bin.
set -euo pipefail

VERSION=10.34.4
SHA256=7116b1faf2c2174ff1d4fb663b15f43212828d931b92c5c3e35aa12c047d7a01

dir="$(mktemp -d)"
curl -fsSL --retry 3 -o "$dir/azcopy.tar.gz" \
  "https://github.com/Azure/azure-storage-azcopy/releases/download/v${VERSION}/azcopy_linux_amd64_${VERSION}.tar.gz"
echo "${SHA256}  $dir/azcopy.tar.gz" | sha256sum -c -
tar -xzf "$dir/azcopy.tar.gz" -C "$dir" --strip-components=1
install -D -m 0755 "$dir/azcopy" "$HOME/.local/bin/azcopy"
rm -rf "$dir"
