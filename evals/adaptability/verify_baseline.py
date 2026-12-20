"""Verify the original files and recovery ZIP without modifying any study data."""

from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

BASELINE = Path("output/adaptability/baseline/baseline.json")
ARCHIVE_SHA256 = "af3db6b3497784ceb08b8c500d080a2afe962a7bb76fb77ad81a7a0e389f0428"


def digest(path):
    h = sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def verify():
    inventory = json.loads(BASELINE.read_text())
    path = Path(inventory["archive"])
    if digest(path) != ARCHIVE_SHA256 or inventory["archive_sha256"] != ARCHIVE_SHA256:
        raise SystemExit("Archive digest mismatch")
    saved = inventory["archived_sha256"]
    protected = inventory["protected_in_place_sha256"]
    with ZipFile(path) as z:
        if sorted(z.namelist()) != sorted(saved):
            raise SystemExit("Archive membership changed")
        for name, expected in saved.items():
            if sha256(z.read(name)).hexdigest() != expected:
                raise SystemExit(f"Archive content mismatch in {name}")
    differences = [
        name
        for name, h in {**saved, **protected}.items()
        if not Path(name).is_file() or digest(Path(name)) != h
    ]
    if differences:
        raise SystemExit("Original files changed or missing\n" + "\n".join(differences))
    print(
        f"Verified recovery ZIP and {len(saved)} original files, plus {len(protected)} protected files in place."
    )


if __name__ == "__main__":
    verify()
