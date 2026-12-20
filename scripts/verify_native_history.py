"""Read-only history audit after the approved local MongoDB login change.

The original historical verifier still detects the changed application connector.
Require both its original bytes and the exact authenticated revision.
"""

import hashlib
import json
import zipfile
from pathlib import Path

from evals.adaptability.verify_baseline import ARCHIVE_SHA256, BASELINE, digest
from evals.exploration.kit.preserve import inventory


def check(ok, what):
    if not ok:
        raise RuntimeError(what)


def archive(path, expected, entries):
    check(digest(path) == expected, "archive checksum " + str(path))
    with zipfile.ZipFile(path) as z:
        check(sorted(z.namelist()) == sorted(entries), "archive members")
        for name, h in entries.items():
            check(hashlib.sha256(z.read(name)).hexdigest() == h, name)


def verify_history():
    original = json.loads(BASELINE.read_text())
    saved = original["archived_sha256"]
    protected = original["protected_in_place_sha256"]
    archive(Path(original["archive"]), ARCHIVE_SHA256, saved)
    connector = "esi/storage.py"
    changed = [k for k, v in {**saved, **protected}.items() if digest(Path(k)) != v]
    check(changed == [connector], f"unexpected original file differences {changed}")
    backup = Path("output/native/auth-001/storage.py")
    check(digest(backup) == saved[connector], "original storage backup")
    current = digest(Path(connector))
    check(
        current == "0d1b8e873cb56c9d0d5746073bfd934c39c3aa5b6cc5275da8e1dcdb90a8a6b9",
        "authenticated storage changed",
    )
    p = Path("output/exploration/baseline")
    second = json.loads((p / "baseline.json").read_text())
    check(inventory() == second["files"], "study 2 inventory")
    archive(p / "study2.zip", second["sha256"], second["files"])
    p = Path("output/exploration/study-003")
    third = json.loads((p / "checksums.json").read_text())
    for k, h in third.items():
        check(digest(p / k) == h, k)
    return {
        "archived_originals": len(saved),
        "archived_files_changed_in_workspace": changed,
        "original_storage_sha256": saved[connector],
        "authenticated_storage_sha256": current,
        "protected_in_place": len(protected),
        "study2": len(second["files"]),
        "study3": len(third),
    }


if __name__ == "__main__":
    print(json.dumps(verify_history(), indent=2))
