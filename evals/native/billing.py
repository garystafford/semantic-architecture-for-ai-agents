"""Conservative standard Luna prices, measured in millionths of one USD.

Use only API usage for actual requests. The full advertised context bounds
a future request even when serialization size is unrelated to token count.
"""

CONTEXT = 1_050_000
SHORT = 272_000


def micro_usd(inputs, outputs):
    # Do not count on any cache discount for the hard cap or the study comparison.
    if inputs <= SHORT:
        return (inputs + 5 * outputs) / 10
    return (20 * inputs + 75 * outputs) / 100
