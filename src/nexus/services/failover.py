"""Pure selection policy. Lower priority numbers and scores win."""

import math

from ..policy import score


def window(c):
    return max(
        c.monitoring.failures,
        math.ceil(c.monitoring.window / c.monitoring.interval) + 1,
    )


def choose(c, hist, current):
    r = c.routing

    def alive(n):
        return n in hist and hist[n] and any(v is not None for v in hist[n][-1])

    def lost(n):
        count = c.monitoring.failures
        return n not in hist or (
            len(hist[n]) >= count
            and all(v is None for row in list(hist[n])[-count:] for v in row)
        )

    def cost(n):
        return score(hist[n]) + r.metered_penalty * c.uplinks[n].metered

    def priority(n):
        return c.uplinks[n].priority, n

    healthy = [n for n, u in c.uplinks.items() if u.enabled and alive(n)]
    if r.mode == "manual":
        if r.manual in healthy:
            return r.manual, "manual selection"
        if r.strict:
            return None, "strict manual uplink unavailable"
        if current == r.manual and not lost(current):
            return current, "confirming loss"
    if not healthy:
        if current in c.uplinks and c.uplinks[current].enabled and not lost(current):
            return current, "confirming loss"
        return None, "no healthy uplink"
    if current not in c.uplinks or not c.uplinks[current].enabled or lost(current):
        return min(
            healthy, key=priority
        ), "manual fallback" if r.mode == "manual" else "previous uplink unavailable"
    if current not in healthy:
        return current, "confirming loss"
    ready = [n for n in healthy if len(hist[n]) >= window(c)]
    if current not in ready:
        return current, "collecting samples"
    best = min(ready, key=lambda n: (cost(n), priority(n)))
    near = min((n for n in ready if cost(n) <= cost(best) * 1.05), key=priority)
    if priority(near) < priority(current) and cost(near) <= 1.05 * cost(current):
        return near, "preferred priority at similar quality"
    if (
        best != current
        and cost(best) < cost(current)
        and cost(best) <= (1 - r.switch_threshold) * cost(current)
    ):
        return best, "quality improvement exceeded threshold"
    return current, "within hysteresis"
