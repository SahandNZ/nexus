"""Exercise the dashboard and rates with synthetic link counters."""

import contextlib
import curses
import io
import json
from unittest.mock import Mock, patch

from support import Isolated

from nexus import cli
from nexus.cli.dashboard import clip, dashboard, interactive
from nexus.services.traffic import Traffic, counters, rates


class WatchTests(Isolated):
    def setUp(self):
        super().setUp()
        self.data = dict(
            version="test",
            service="inactive",
            mode=None,
            path="1.1.1.1 via 192.0.2.1 dev wlan0",
            links=[{"device": "wlan0", "state": "connected", "ipv4": "192.0.2.2/24"}],
            uplinks={},
        )
        self.mock("nexus.services.traffic.status", side_effect=self.data.copy)
        self.mock(
            "nexus.services.traffic.routes",
            return_value=[{"dev": "wlan0", "metric": 600}],
        )

    def source(self):
        self.mock(
            "nexus.services.traffic.counters",
            side_effect=lambda: {
                "lo": (1, 10, 10),
                "eth0": (2, 0, 0),
                "wlan0": (3, 2048, 0),
            },
        )
        return Traffic()

    def test_link_stats(self):
        stats = {"rx": {"bytes": 12}, "tx": {"bytes": 19}}
        rows = [
            {"ifname": "lab", "ifindex": 3, "stats64": stats},
            {"ifname": "lab2", "ifindex": 4, "stats": stats},
            {},
        ]
        invoke = self.mock("nexus.services.traffic.run", return_value=json.dumps(rows))
        self.assertEqual(counters(), {"lab": (3, 12, 19), "lab2": (4, 12, 19)})
        invoke.assert_called_once_with("ip", "-j", "-s", "link", "show")

    def test_sample_rates_and_replaced_interface(self):
        old = (3, 20, 80)
        self.assertEqual(rates(old, (3, 100, 100), 2), (40, 10))
        self.assertEqual(rates(old, (3, 1, 100), 2), (None, 10))
        for previous, dt in [(None, 1), ((2, 1, 1), 1), (old, 0)]:
            self.assertEqual(rates(previous, old, dt), (None, None))

    def test_live_route_and_counters_without_service(self):
        source = self.source()
        clock = self.mock("nexus.services.traffic.time.monotonic", side_effect=[2, 4])
        first = source.read()
        self.assertEqual([d["device"] for d in first["traffic"]], ["wlan0", "eth0"])
        self.assertIsNone(first["traffic"][0]["rx"])
        source.previous["wlan0"] = (3, 0, 0)
        report = source.read()
        self.assertEqual(clock.call_count, 2)
        self.assertEqual(report["traffic"][0]["rx"], 1024)
        lines = "\n".join(line for _, line in dashboard(report, 120))
        for value in ("* wlan0", "192.0.2.2/24", "1.0 KiB", "TX total", "metric 600"):
            self.assertIn(value, lines)
        self.assertNotIn("RX total", str(dashboard(report, 75)))

    def test_router_health_and_terminal_safety(self):
        report = self.source().read()
        report.update(
            mode="manual",
            manual="home",
            strict=True,
            last_check=1,
            ap={"ssid": "Lab\x1b[2J\n", "connected": True, "client_count": 0},
            uplinks={
                "home": {
                    "interface": "wlan0",
                    "enabled": True,
                    "connected": True,
                    "healthy": True,
                    "loss": 0,
                    "latency_ms": 0,
                    "variation_ms": 0,
                    "score": 0,
                    "channel": 6,
                    "frequency_mhz": 2437,
                    "signal_dbm": -50,
                }
            },
        )
        lines = "\n".join(line for _, line in dashboard(report, 100))
        for value in (
            "manual / home strict",
            "* home",
            "Clients 0",
            "RTT 0 ms",
            "Score 0",
            "Loss 0.0%",
            "Jitter 0 ms",
            "-50 dBm",
        ):
            self.assertIn(value, lines)
        self.assertNotIn("\x1b", lines)
        self.assertEqual(clip("A界B", 3), "A界")
        self.assertTrue(all(len(s) <= 18 for _, s in dashboard(report, 18)))

    def test_no_terminal_once_and_count(self):
        self.source()
        delay = self.mock("nexus.cli.dashboard.time.sleep")
        self.mock("sys.stdin.isatty", return_value=False)
        self.mock("os.geteuid", return_value=1000)
        for args, expected in [
            ([], 1),
            (["--once"], 1),
            (["--count", "2", "-n", ".5"], 2),
        ]:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(cli.main(["watch", *args]), 0)
            self.assertEqual(out.getvalue().count("NEXUS test"), expected)
            self.assertNotIn("\x1b", out.getvalue())
        delay.assert_called_once_with(0.5)

    def test_invalid_arguments(self):
        parser = cli.parser()
        for args in (
            ["--count", "0"],
            ["-n", ".1"],
            ["-n", "nan"],
            ["-n", "301"],
            ["--once", "--count", "1"],
        ):
            with (
                self.assertRaises(SystemExit),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                parser.parse_args(["watch", *args])

    def test_pause_scroll_refresh_retry_and_exit(self):
        source = Mock()
        report = self.source().read()
        source.read.side_effect = [report, RuntimeError("sample error"), report]
        screen = Mock()
        screen.getmaxyx.return_value = (8, 70)
        screen.getch.side_effect = [
            ord("p"),
            curses.KEY_DOWN,
            ord("r"),
            ord(" "),
            ord("q"),
        ]
        with patch("curses.curs_set"), patch("curses.has_colors", return_value=False):
            interactive(screen, source, 2)
        frames = str(screen.addstr.call_args_list)
        self.assertIn("PAUSED", frames)
        self.assertIn("sample error", frames)
        self.assertEqual(source.read.call_count, 3)

    def test_install_preview_is_unprivileged(self):
        self.mock("os.geteuid", return_value=1000)
        install = self.mock("nexus.cli.commands.install.install")
        self.assertEqual(cli.main(["install", "--dry-run"]), 0)
        self.assertTrue(install.call_args.args[0].dry_run)
