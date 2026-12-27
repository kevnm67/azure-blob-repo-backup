"""Back up a repository to Azure Blob Storage with azcopy.

Inputs arrive as BACKUP_* environment variables (see action.yml).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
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
# Matches .git at any depth: actions/checkout can leave the workflow token there.
GIT_DIR_REGEX = r"(^|/)\.git(/|$)"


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


def executable(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise BackupError(f"{name} is not on PATH")
    return path


def redact(text: str, sas_token: str) -> str:
    if sas_token:
        text = text.replace(sas_token, "***")
    return re.sub(r"sig=[^&\s\"']+", "sig=***", text)


def has_files(source: Path) -> bool:
    """True when there is something to upload: a regular file outside .git (azcopy skips symlinks)."""
    for folder, dirs, files in os.walk(source):
        dirs[:] = [d for d in dirs if d != ".git"]
        if any(name != ".git" and not os.path.islink(os.path.join(folder, name)) for name in files):
            return True
    return False


def run_azcopy(args: list[str], config: Config, work: Path, env: Mapping[str, str]) -> None:
    child = dict(env)
    child.pop("BACKUP_SAS_TOKEN", None)
    child["AZCOPY_LOG_LOCATION"] = str(work / "logs")
    child["AZCOPY_JOB_PLAN_LOCATION"] = str(work / "plans")
    if config.sas_token:
        child.pop("AZCOPY_AUTO_LOGIN_TYPE", None)
    else:
        child["AZCOPY_AUTO_LOGIN_TYPE"] = "AZCLI"
    command = [executable("azcopy"), *args, "--from-to=LocalBlob", "--log-level=ERROR"]
    result = subprocess.run(
        command, env=child, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace"
    )
    print(redact(result.stdout, config.sas_token), flush=True)
    if result.returncode != 0:
        raise BackupError(f"azcopy failed with exit code {result.returncode}")


def mirror_files(config: Config, work: Path, env: Mapping[str, str]) -> None:
    # An empty source is a missing checkout; with delete-extraneous it would wipe the backup.
    if not has_files(config.source):
        raise BackupError("source has no files; run actions/checkout first")
    args = [
        "sync",
        str(config.source),
        config.target(),
        "--recursive",
        "--mirror-mode=true",
        "--put-md5",
        f"--delete-destination={str(config.delete_extraneous).lower()}",
        f"--exclude-regex={GIT_DIR_REGEX}",
    ]
    run_azcopy(args, config, work, env)


def git(*args: str, cwd: Path) -> str:
    result = subprocess.run([executable("git"), *args], cwd=cwd, capture_output=True, text=True, errors="replace")
    if result.returncode != 0:
        raise BackupError(f"git {args[0]} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def create_bundle(source: Path, work: Path, ref_name: str) -> Path:
    """Bundle every branch (local and origin) and tag, so a plain clone restores them."""
    if not (source / ".git").exists():
        raise BackupError("bundle mode needs source to be the root of a git checkout")
    if git("rev-parse", "--is-shallow-repository", cwd=source) == "true":
        raise BackupError("checkout is shallow; set fetch-depth: 0 on actions/checkout")

    bare = work / "bare.git"
    git("init", "--quiet", "--bare", str(bare), cwd=work)
    # --no-prune: with fetch.prune set, the second fetch would delete what the first collected.
    fetch = ("fetch", "--quiet", "--no-prune", str(source))
    git(*fetch, "+refs/heads/*:refs/heads/*", "+refs/tags/*:refs/tags/*", cwd=bare)
    # Second fetch: origin's view of a branch wins over a local one.
    git(*fetch, "+refs/remotes/origin/*:refs/heads/*", "^refs/remotes/origin/HEAD", cwd=bare)

    branches = git("for-each-ref", "--format=%(refname:short)", "refs/heads", cwd=bare).splitlines()
    if not branches:
        raise BackupError("no branches to bundle")
    head = next((b for b in (ref_name, "main", "master") if b in branches), branches[0])
    git("symbolic-ref", "HEAD", f"refs/heads/{head}", cwd=bare)

    bundle = work / "repository.bundle"
    git("bundle", "create", str(bundle), "--all", cwd=bare)
    git("bundle", "verify", str(bundle), cwd=bare)
    return bundle


def upload_bundle(config: Config, work: Path, env: Mapping[str, str]) -> None:
    bundle = create_bundle(config.source, work, env.get("GITHUB_REF_NAME", ""))
    run_azcopy(
        ["copy", str(bundle), config.target(config.bundle_name), "--overwrite=true", "--put-md5"], config, work, env
    )


def main(env: Mapping[str, str] | None = None) -> int:
    env = os.environ if env is None else env
    try:
        config = load_config(env)
        if config.sas_token:
            print(f"::add-mask::{config.sas_token}", flush=True)
        work = Path(tempfile.mkdtemp(prefix="blob-backup-", dir=env.get("RUNNER_TEMP") or None))
        try:
            action = mirror_files if config.mode == "files" else upload_bundle
            action(config, work, env)
        finally:
            shutil.rmtree(work, ignore_errors=True)
    except BackupError as error:
        message = redact(str(error), env.get("BACKUP_SAS_TOKEN", "").strip().removeprefix("?"))
        # Workflow commands are one line; encode what the runner would otherwise parse.
        escaped = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::error::{escaped}", flush=True)
        return 1

    destination = f"{config.url}/{config.bundle_name}" if config.mode == "bundle" else config.url
    if env.get("GITHUB_OUTPUT"):
        with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            output.write(f"destination={destination}\n")
    print(f"Backup complete: {destination}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
