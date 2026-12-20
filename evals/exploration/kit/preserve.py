"""Read-only baseline audit except when creating a new recovery copy."""

import sys, hashlib, json, zipfile
from pathlib import Path
from evals.adaptability.verify_baseline import verify

BASE = Path("output/adaptability/runs/reuse-001")


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def inventory():
    paths = [Path("evals/adaptability"), BASE, Path("output/adaptability/baseline")]
    return {
        str(p): digest(p)
        for root in paths
        for p in sorted(root.rglob("*"))
        if p.is_file() and not p.is_symlink() and "__pycache__" not in p.parts
    }


if __name__ == "__main__":
    verify()
    where = Path(sys.argv[1])
    archive = where / "study2.zip"
    manifest = where / "baseline.json"
    data = inventory()
    if "--preserve" in sys.argv:
        where.mkdir(parents=True, exist_ok=False)
        with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as z:
            for file in data:
                z.write(file, file)
        manifest.write_text(
            json.dumps(dict(files=data, sha256=digest(archive)), indent=2)
        )
    old = json.loads(manifest.read_text())
    assert data == old["files"] and digest(archive) == old["sha256"]
    with zipfile.ZipFile(archive) as z:
        assert len(z.namelist()) == len(data)
        assert all(hashlib.sha256(z.read(k)).hexdigest() == v for k, v in data.items())
    print("Verified study 2 files and archive:", len(data), digest(archive))
