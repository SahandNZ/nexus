"""Pure path scoring."""

import statistics


def score(rows):
    samples = [x for row in rows for x in row if x is not None]
    if not samples:
        return float("inf")
    loss = 1 - len(samples) / sum(map(len, rows))
    return statistics.median(samples) + 0.5 * statistics.pstdev(samples) + 400 * loss
