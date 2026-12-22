"""Synthetic procfs samples. No host metrics are needed for these tests."""

from support import Isolated

from nexus.services import resources
from nexus.services.resources import Ticks, cpu_ticks, memory, utilization


class ResourceTests(Isolated):
    def test_guest_ticks_already_counted_and_iowait_is_idle(self):
        stat = self.tmp / "stat"
        self.mock("nexus.services.resources.CPU", stat)
        stat.write_text(
            "cpu  20 10 10 50 5 2 2 1 8 4\n"
            "cpu0 10 5 5 25 2 1 1 1 4 2\n"
            "cpu2 10 5 5 25 3 1 1 0 4 2\n"
            "intr 2026\n"
        )
        self.assertEqual(
            cpu_ticks(),
            {"cpu": Ticks(45, 55), "cpu0": Ticks(23, 27), "cpu2": Ticks(22, 28)},
        )
        self.assertEqual(utilization(Ticks(20, 30), Ticks(45, 55)), 50)
        self.assertEqual(utilization(Ticks(20, 30), Ticks(20, 40)), 0)
        self.assertEqual(utilization(Ticks(20, 30), Ticks(30, 30)), 100)

    def test_missing_reset_and_unchanged_counters(self):
        current = Ticks(10, 20)
        for previous in (None, current, Ticks(11, 1), Ticks(0, 21)):
            self.assertIsNone(utilization(previous, current))
        self.mock("nexus.services.resources.CPU", self.tmp / "missing")
        self.assertEqual(cpu_ticks(), {})

    def test_memory_uses_available_and_checks_units(self):
        path = self.tmp / "meminfo"
        self.mock("nexus.services.resources.MEMORY", path)
        self.assertIsNone(memory())
        path.write_text("MemTotal: 2048 kB\nMemFree: 12 kB\nMemAvailable: 512 kB\n")
        self.assertEqual(memory(), (1536 * 1024, 2048 * 1024))
        for value in ("", "0 MB", "bad kB", "2049 kB", "-5 kB"):
            path.write_text(f"MemTotal: 2048 kB\nMemAvailable: {value}\n")
            self.assertIsNone(resources.memory())
