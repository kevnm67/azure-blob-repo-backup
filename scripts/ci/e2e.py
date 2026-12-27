"""End-to-end check of the action against Azurite: `setup` before it runs, `verify` after."""

import os
import sys
import time
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))

from azurite import account_sas, blobs, request  # noqa: E402

ENDPOINT = "http://127.0.0.1:10000/devstoreaccount1"
CONTAINER = "e2e"


def setup() -> None:
    sas = account_sas()
    for attempt in range(30):
        try:
            request(ENDPOINT, CONTAINER, sas, "PUT", restype="container")
            break
        except (urllib.error.URLError, ConnectionError):
            if attempt == 29:
                raise
            time.sleep(1)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"sas={sas}\n")


def verify() -> None:
    names = blobs(ENDPOINT, CONTAINER, os.environ["SAS"])
    missing = {"files/action.yml", "files/src/backup.py", "bundle/repository.bundle"} - names
    if missing:
        sys.exit(f"missing blobs: {sorted(missing)}")
    if any("/.git/" in name for name in names):
        sys.exit("a .git directory was uploaded")
    print(f"{len(names)} blobs uploaded as expected")


if __name__ == "__main__":
    {"setup": setup, "verify": verify}[sys.argv[1]]()
