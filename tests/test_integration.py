"""Real azcopy against a real Azurite. Run with scripts/ci/run-tests.sh."""

import os
import shutil
import subprocess
import uuid

import pytest
from azurite import ACCOUNT, account_sas, blobs, request

import backup

ENDPOINT = os.environ.get("AZURITE_BLOB_ENDPOINT", "")

pytestmark = pytest.mark.skipif(not (ENDPOINT and shutil.which("azcopy")), reason="needs azcopy and Azurite")


@pytest.fixture
def azure(tmp_path):
    sas, container = account_sas(), f"test-{uuid.uuid4().hex[:12]}"
    request(ENDPOINT, container, sas, "PUT", restype="container")
    source = tmp_path / "source"
    (source / "dir" / ".git").mkdir(parents=True)
    (source / ".git").mkdir()
    for name in ("a.txt", "dir/b.txt", ".github-keep", ".git/config", "dir/.git/config"):
        (source / name).write_text("one")
    env = {
        # Only what azcopy and git need: pytest prints this dict when an assertion fails.
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "BACKUP_ACCOUNT_NAME": ACCOUNT,
        "BACKUP_CONTAINER": container,
        "BACKUP_DESTINATION_PREFIX": "owner/repo",
        "BACKUP_ENDPOINT": ENDPOINT,
        "BACKUP_SAS_TOKEN": sas,
        "GITHUB_WORKSPACE": str(source),
        "RUNNER_TEMP": str(tmp_path),
    }
    yield source, container, sas, env
    request(ENDPOINT, container, sas, "DELETE", restype="container")


def test_files_mirror(azure):
    source, container, sas, env = azure
    mirrored = {"owner/repo/a.txt", "owner/repo/dir/b.txt", "owner/repo/.github-keep"}

    assert backup.main(env) == 0
    assert blobs(ENDPOINT, container, sas) == mirrored

    # A changed file is overwritten even when its timestamp is older than the blob.
    (source / "a.txt").write_text("two")
    os.utime(source / "a.txt", (0, 0))
    (source / "dir" / "b.txt").unlink()
    assert backup.main(env) == 0
    assert request(ENDPOINT, f"{container}/owner/repo/a.txt", sas) == b"two"
    assert blobs(ENDPOINT, container, sas) == mirrored

    env["BACKUP_DELETE_EXTRANEOUS"] = "true"
    assert backup.main(env) == 0
    assert blobs(ENDPOINT, container, sas) == mirrored - {"owner/repo/dir/b.txt"}


def test_delete_stays_inside_prefix(azure):
    source, container, sas, env = azure
    assert backup.main({**env, "BACKUP_DESTINATION_PREFIX": "owner/repo-other"}) == 0
    (source / "a.txt").unlink()
    assert backup.main({**env, "BACKUP_DELETE_EXTRANEOUS": "true"}) == 0
    assert "owner/repo-other/a.txt" in blobs(ENDPOINT, container, sas)


def test_bundle_upload(azure, tmp_path):
    source, container, sas, env = azure
    shutil.rmtree(source / ".git")
    shutil.rmtree(source / "dir" / ".git")
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "one"]):
        subprocess.run(["git", *identity, *args], cwd=source, check=True)

    assert backup.main({**env, "BACKUP_MODE": "bundle"}) == 0

    bundle = tmp_path / "restored.bundle"
    bundle.write_bytes(request(ENDPOINT, f"{container}/owner/repo/repository.bundle", sas))
    subprocess.run(["git", "clone", "-q", str(bundle), str(tmp_path / "restored")], check=True)
    assert (tmp_path / "restored" / "a.txt").read_text() == "one"
