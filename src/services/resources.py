"""Linux host metrics for watch. Missing procfs data must not hide network stats."""

from pathlib import Path
from typing import NamedTuple

CPU = Path("/proc/stat")
MEMORY = Path("/proc/meminfo")


class Ticks(NamedTuple):
    busy: int
    idle: int


def cpu_ticks() -> dict[str, Ticks]:
    result = {}
    try:
        with CPU.open(encoding="ascii") as stream:
            for line in stream:
                if not line.startswith("cpu"):
                    break
                name, *fields = line.split()
                if len(fields) < 4:
                    continue
                # Guest time is already counted in user and nice. Treat I/O wait as idle.
                values = list(map(int, fields[:8]))
                idle = sum(values[3:5])
                result[name] = Ticks(sum(values) - idle, idle)
    except (OSError, ValueError):
        return {}
    return result


def utilization(old: Ticks | None, new: Ticks) -> float | None:
    if old is None:
        return None
    busy, idle = new.busy - old.busy, new.idle - old.idle
    if busy < 0 or idle < 0 or busy + idle == 0:
        return None
    return 100 * busy / (busy + idle)


def memory() -> tuple[int, int] | None:
    """Return used and total bytes, accounting for reclaimable cache."""
    values = {}
    try:
        for line in MEMORY.read_text(encoding="ascii").splitlines():
            key, _, raw = line.partition(":")
            if key in ("MemTotal", "MemAvailable"):
                number, unit = raw.split()
                if unit != "kB":
                    return None
                values[key] = int(number) * 1024
        total, available = values["MemTotal"], values["MemAvailable"]
    except (OSError, ValueError, KeyError):
        return None
    return (total - available, total) if total > 0 and 0 <= available <= total else None
