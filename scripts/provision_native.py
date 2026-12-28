"""Provision this local demo without resetting data or existing credentials.

No business data writes. New principals only. Stops on collisions. Passwords are
retained separately from source code. Use the same private files for recovery.
"""

import os
import secrets
import subprocess
import sys
from pathlib import Path

from pymongo import MongoClient

HOME = (
    Path(os.getenv("HARBOR_OPERATOR_DIR", Path(os.environ["HC16_HOME"]) / "operator"))
    if os.getenv("HARBOR_OPERATIONAL") == "1"
    else Path.home() / ".config" / "enterprise-semantic-intelligence"
)


def password(label):
    f = HOME / (label + ".secret")
    if not f.exists():
        with f.open("x") as w:
            w.write(secrets.token_hex(32) + "\n")
    if f.is_symlink() or f.stat().st_mode & 0o077 or f.stat().st_uid != os.getuid():
        raise RuntimeError("unsafe credential location")
    value = f.read_text().strip()
    if len(value) != 64 or any(v not in "abcdef0123456789" for v in value):
        raise RuntimeError("invalid local secret")
    return value


def admin():
    return MongoClient(
        "kyc" if os.getenv("HARBOR_SOURCE_DOCKER") == "1" else "127.0.0.1",
        int(os.getenv("ESI_MONGO_PORT", "27018")),
        username="esi_local_admin",
        authSource="admin",
        password=password("mongo_admin"),
        serverSelectionTimeoutMS=5000,
    )


def bootstrap_kyc():
    """For a fresh authenticated volume. Never toggle authorization."""
    if (HOME / "mongo_admin.secret").exists():
        with admin() as client:
            if client.kyc.command("usersInfo", "esi_app")["users"]:
                print("KYC app user already configured")
                return
    else:
        # MongoDB's localhost exception allows only the first administrator here.
        js = """const p = require('fs').readFileSync(0, 'utf8').trim()
        db.getSiblingDB('admin').createUser({user:'esi_local_admin', pwd:p, roles:['root']})"""
        result = subprocess.run(
            [
                "docker",
                "compose",
                "-f",
                "compose.data-sources.yaml",
                "exec",
                "-T",
                "kyc",
                "mongosh",
                "--quiet",
                "--norc",
                "--eval",
                js,
            ],
            input=password("mongo_admin").encode(),
            capture_output=True,
            check=False,
        )
        if result.returncode:
            raise RuntimeError("first MongoDB administrator could not be created")
    with admin() as c:
        c.kyc.command(
            "createUser", "esi_app", pwd=password("mongo_app"), roles=["readWrite"]
        )
    print("KYC app login initialized")


if __name__ == "__main__":
    os.umask(0o077)
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (
        HOME.is_symlink()
        or HOME.stat().st_mode & 0o077
        or HOME.stat().st_uid != os.getuid()
    ):
        raise SystemExit("unsafe credential directory")
    if sys.argv[1:] != ["bootstrap-kyc"]:
        raise SystemExit("Usage: python -m scripts.provision_native bootstrap-kyc")
    bootstrap_kyc()
