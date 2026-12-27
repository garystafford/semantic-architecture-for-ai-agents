"""Open the five source systems for an isolated, named population."""

import re
from contextlib import ExitStack, contextmanager

from ..storage import clickhouse, mongo, relational


class Snapshot:
    def __init__(self, name="bank"):
        if not re.fullmatch("[a-z][a-z0-9_]{0,19}", name):
            raise ValueError(
                "Snapshot names must use 1-20 lowercase letters, digits or underscores"
            )
        self.name = name
        self.prefix = f"e3_{name}_"

    @contextmanager
    def open(self):
        with ExitStack() as stack:
            self.kyc = stack.enter_context(mongo())["kyc"]
            self.sql = {
                s: stack.enter_context(relational(s))
                for s in ("core", "risk", "lending")
            }
            self.trades = clickhouse()
            stack.callback(self.trades.close)
            yield self
