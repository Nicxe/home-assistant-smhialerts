"""Verify the exact asset that semantic-release will attach to the draft."""

import hashlib
import io
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import zipfile


def verify_release(revision: str, version: str) -> None:
    """Allow only the release version to differ from the tested integration."""
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if revision != head or revision != os.environ["GITHUB_SHA"]:
        raise SystemExit("Release revision differs from the validated revision")

    tree = subprocess.check_output(
        ["git", "archive", "--format=zip", f"{revision}:custom_components/smhi_alerts"]
    )
    asset = Path("custom_components/smhi_alerts.zip").read_bytes()
    with (
        zipfile.ZipFile(io.BytesIO(tree)) as source,
        zipfile.ZipFile(io.BytesIO(asset)) as package,
    ):
        if "manifest.json" not in package.namelist():
            raise SystemExit("Missing integration manifest")
        if sorted(package.namelist()) != sorted(source.namelist()):
            raise SystemExit("Unexpected, missing or duplicate archive entries")
        for entry in package.infolist():
            if stat.S_ISLNK(entry.external_attr >> 16):
                raise SystemExit(f"Unexpected symlink in archive: {entry.filename}")
            expected = source.read(entry.filename)
            if entry.filename == "manifest.json":
                expected, count = re.subn(
                    rb'("version"\s*:\s*")[^"]*"',
                    rb"\g<1>" + version.encode() + b'"',
                    expected,
                )
                if count != 1:
                    raise SystemExit("Expected one manifest version")
            if package.read(entry) != expected:
                raise SystemExit(f"Unexpected archive content: {entry.filename}")

    print(
        f"Verified smhi_alerts.zip for {revision} (SHA-256 {hashlib.sha256(asset).hexdigest()})"
    )


if __name__ == "__main__":
    verify_release(*sys.argv[1:])
