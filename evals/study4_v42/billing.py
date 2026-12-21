"""Conservative Sol ceiling with every input at the default cache-write price in microdollars. Native maxima for reservations only."""

CONTEXT = 922_000
MAX_OUTPUT = 128_000


def micro_usd(inputs, outputs):
    if inputs <= 272_000:
        return 2.5 * inputs + 10 * outputs
    return 5 * inputs + 15 * outputs


def metered(inputs, outputs, cached=0, writes=None):
    from .contract import Halt

    if writes is None:
        writes = inputs - cached
    if not (0 <= cached <= inputs and 0 <= writes <= inputs - cached and outputs >= 0):
        raise Halt("invalid usage")
    return ((inputs - cached - writes) * 2 + cached * 0.1 + writes * 2.5) * (
        2 if inputs > 272000 else 1
    ) + outputs * (15 if inputs > 272000 else 10)
