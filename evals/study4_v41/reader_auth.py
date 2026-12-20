"""Read local demo credentials from private files outside the repository."""

import os
import stat
from pathlib import Path


def local_password(name):
    if name not in {
        "mongo_app",
        "study41_kyc",
        "study41_core",
        "study41_lending",
        "study41_trading",
        "study41_risk",
    }:
        raise ValueError("Unknown local principal")
    folder = Path.home() / ".config" / "enterprise-semantic-intelligence"
    path = folder / (name + ".secret")
    for item, kind in ((folder, stat.S_ISDIR), (path, stat.S_ISREG)):
        info = item.lstat()
        if not kind(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise PermissionError(
                "Local demo credentials must be private to the current user"
            )
    password = path.read_text().strip()
    if not password:
        raise ValueError("Empty database password")
    return password
