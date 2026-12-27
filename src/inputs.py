"""Read and validate the action's inputs (BACKUP_* environment variables, see action.yml)."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlsplit

# Hosts azcopy may receive an Entra ID token for (its trusted-suffix defaults).
TRUSTED_SUFFIXES = (
    ".core.windows.net",
    ".core.chinacloudapi.cn",
    ".core.usgovcloudapi.net",
    ".storage.azure.net",
)
LOOPBACK_HOSTS = ("127.0.0.1", "localhost")
ACCOUNT_RE = re.compile(r"[a-z0-9]{3,24}")
CONTAINER_RE = re.compile(r"\$web|(?!.*--)[a-z0-9][a-z0-9-]{1,61}[a-z0-9]")
SEGMENT_RE = re.compile(r"[A-Za-z0-9._-]+")


class BackupError(Exception):
    """A problem to report to the workflow log."""


@dataclass(frozen=True)
class Config:
    source: Path
    url: str
    mode: str
    delete_extraneous: bool
    bundle_name: str
    sas_token: str

    def target(self, blob: str = "") -> str:
        """Destination URL for azcopy, with the SAS token when one is used."""
        url = f"{self.url}/{quote(blob)}" if blob else self.url
        return f"{url}?{self.sas_token}" if self.sas_token else url


def _prefix(value: str) -> str:
    prefix = value.strip("/")
    if not prefix:
        return ""
    for segment in prefix.split("/"):
        if segment in (".", "..") or not SEGMENT_RE.fullmatch(segment):
            raise BackupError("destination-prefix may only use letters, digits, '.', '_', '-' and '/'")
    return prefix


def _endpoint(value: str, account: str, sas_token: str) -> str:
    if not value:
        return f"https://{account}.blob.core.windows.net"
    parts = urlsplit(value)
    host = parts.hostname or ""
    if parts.query or parts.fragment or parts.username or parts.password:
        raise BackupError("endpoint must be a plain URL; pass a token with sas-token")
    if host in LOOPBACK_HOSTS and parts.scheme in ("http", "https"):
        if not sas_token:
            raise BackupError("a local endpoint needs sas-token")
    elif parts.scheme != "https" or not host.endswith(TRUSTED_SUFFIXES):
        raise BackupError("endpoint must be an https Azure Storage URL")
    return value.rstrip("/")


def _mode(env_get) -> tuple[str, bool, str]:
    mode = env_get("MODE", "files")
    if mode not in ("files", "bundle"):
        raise BackupError("mode must be 'files' or 'bundle'")
    delete = env_get("DELETE_EXTRANEOUS", "false").lower()
    if delete not in ("true", "false"):
        raise BackupError("delete-extraneous must be 'true' or 'false'")
    if delete == "true" and mode == "bundle":
        raise BackupError("delete-extraneous only applies to files mode")
    bundle_name = env_get("BUNDLE_NAME", "repository.bundle")
    if bundle_name in (".", "..") or not SEGMENT_RE.fullmatch(bundle_name):
        raise BackupError("bundle-name must be a file name without '/'")
    return mode, delete == "true", bundle_name


def _sas_token(value: str) -> str:
    token = value.removeprefix("?")
    if token and ("sig=" not in token or any(c.isspace() for c in token)):
        raise BackupError("sas-token does not look like a SAS token")
    return token


def _source(workspace_dir: str, value: str) -> Path:
    workspace = Path(workspace_dir).resolve()
    source = (workspace / value).resolve()
    if not source.is_relative_to(workspace):
        raise BackupError("source must be inside the workspace")
    if not source.is_dir():
        raise BackupError("source is not a directory")
    return source


def load_config(env: Mapping[str, str]) -> Config:
    """Validate every input before anything touches the network."""

    def get(name: str, default: str = "") -> str:
        return env.get(f"BACKUP_{name}", "").strip() or default

    account = get("ACCOUNT_NAME")
    if not ACCOUNT_RE.fullmatch(account):
        raise BackupError("account-name must be 3-24 lowercase letters or digits")
    container = get("CONTAINER")
    if not CONTAINER_RE.fullmatch(container):
        raise BackupError("container is not a valid container name")

    mode, delete, bundle_name = _mode(get)
    sas_token = _sas_token(get("SAS_TOKEN"))
    source = _source(env.get("GITHUB_WORKSPACE") or os.getcwd(), get("SOURCE", "."))
    prefix = _prefix(env.get("BACKUP_DESTINATION_PREFIX", "").strip())
    path = f"{container}/{prefix}" if prefix else container
    url = f"{_endpoint(get('ENDPOINT'), account, sas_token)}/{path}"
    return Config(source, url, mode, delete, bundle_name, sas_token)
