"""Minimal Azurite client for the tests: an account SAS and two REST calls, standard library only."""

import base64
import datetime
import hashlib
import hmac
import urllib.request
import xml.etree.ElementTree as ElementTree
from urllib.parse import urlencode

ACCOUNT = "devstoreaccount1"
# Azurite's published development key, the same on every install; it only works against the emulator.
KEY = "Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw=="  # noqa: E501  # gitleaks:allow (public emulator key)  # pragma: allowlist secret


def account_sas() -> str:
    expiry = (datetime.datetime.now(datetime.UTC) + datetime.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    fields = {"sv": "2021-08-06", "ss": "b", "srt": "sco", "sp": "rwdlac", "se": expiry, "spr": "https,http"}
    to_sign = "\n".join(
        [ACCOUNT, fields["sp"], fields["ss"], fields["srt"], "", expiry, "", fields["spr"], fields["sv"], "", ""]
    )
    digest = hmac.new(base64.b64decode(KEY), to_sign.encode(), hashlib.sha256).digest()
    return urlencode({**fields, "sig": base64.b64encode(digest).decode()})


def request(endpoint: str, path: str, sas: str, method: str = "GET", **query: str) -> bytes:
    url = f"{endpoint}/{path}?{urlencode(query) + '&' if query else ''}{sas}"
    with urllib.request.urlopen(urllib.request.Request(url, method=method), timeout=30) as response:
        return response.read()


def blobs(endpoint: str, container: str, sas: str) -> set[str]:
    listing = request(endpoint, container, sas, restype="container", comp="list")
    return {name.text for name in ElementTree.fromstring(listing).iter("Name")}
