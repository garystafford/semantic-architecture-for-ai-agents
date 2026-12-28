"""Short-lived proof of the analyst identity bound to one interaction."""

import hashlib
import hmac
import time


def proof(secret, interaction, expires):
    subject = hashlib.sha256(secret.encode()).hexdigest()
    body = f"harbor7.{subject}.{expires}.{interaction}"
    signature = hmac.digest(secret.encode(), body.encode(), "sha256").hex()
    return f"{subject}.{expires}.{signature}"


def issue(secret, interaction):
    return proof(secret, interaction, int(time.time()) + 120)


def verify(value, interaction, keys):
    parts = value.split(".")
    if (
        len(parts) != 3
        or not value.isascii()
        or not parts[1].isdigit()
        or len(parts[1]) > 12
    ):
        return None
    subject, expires, _ = parts
    key = keys.get(subject)
    if not key or not 0 < int(expires) - time.time() <= 120:
        return None
    return (
        subject
        if hmac.compare_digest(value, proof(key, interaction, expires))
        else None
    )
