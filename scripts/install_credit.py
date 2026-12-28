"""Create a new Harbor Credit 2.0 publication in five fresh source databases."""

import os

from harbor.contract import require
from harbor.native import root
from scripts.credit_bank import BANK
from scripts.credit_example import records
from scripts.load_sources import main as load
from scripts.publish_graph import publish


def install():
    require(
        not any(
            (root() / name).exists() for name in ("releases", "bundles", "secrets")
        ),
        "Existing installation. Do not reload an installed bank.",
    )
    os.umask(0o077)
    load(BANK, "corporate", 250, 1616)
    load("h16worked", "corporate", 2, 1616, producer=records)
    publish("credit2_docker", [BANK, "h16worked"])


if __name__ == "__main__":
    install()
