"""Exercise the dashboard and rates with synthetic link counters."""

import contextlib
import curses
import io
import json
from unittest.mock import Mock, patch

from support import Isolated

from nexus import cli
from nexus.cli.dashboard import cells, clip, dashboard, interactive, spark, viewport
from nexus.services.resources import Ticks
from nexus.services.traffic import Traffic, counters, rates


class WatchTests(Isolated):
    def setUp(self):
        super().setUp()
        self.mock("nexus.services.resources.cpu_ticks", return_value={})
        self.mock("nexus.services.resources.memory", return_value=None)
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

    def test_combining_marks_preserve_terminal_columns(self):
        label = "Cafe\u0301"
        self.assertEqual(cells(label), 4)
        self.assertEqual(clip(label + "界", 4), label)
        self.assertEqual(cells("س\u064eلام"), 4)
        self.assertEqual(cells("界\ufe0f"), 2)
        report = self.source().read()
        report["links"][0]["profile"] = label
        lines = [line for _, line in dashboard(report, 120)]
        header = next(i for i, line in enumerate(lines) if "Interface" in line)
        self.assertIn(label, lines[header + 1])
        self.assertEqual(
            cells(lines[header + 1].split("192.0.2.2")[0]), lines[header].index("IPv4")
        )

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

    def test_chart_history_tracks_route_and_interface_identity(self):
        source = self.source()
        first = source.read()
        for _ in range(100):
            latest = source.read()
        self.assertEqual(first["history"], [(None, None)])
        self.assertEqual(len(latest["history"]), 96)
        self.assertEqual(latest["history"][-1], (0, 0))
        self.assertEqual(spark([None, 0, 1, 8], 4), " ·▁█")
        self.assertEqual(spark([99, 1], 1), "█")
        self.data["path"] = "1.1.1.1 dev eth0"
        self.assertEqual(source.read()["history"], [(0, 0)])
        source.previous["eth0"] = (80, 0, 0)
        self.assertEqual(source.read()["history"], [(None, None)])
        self.data["path"] = ""
        self.assertEqual(source.read()["history"], [])

    def test_switching_profiles_on_one_interface_restarts_chart_and_rates(self):
        self.data["links"][0]["profile"] = "Lab"
        source = self.source()
        source.read()
        self.assertEqual(source.read()["history"][-1], (0, 0))
        self.data["links"][0]["profile"] = "Phone"
        report = source.read()
        self.assertEqual(report["history"], [(None, None)])
        self.assertIsNone(report["traffic"][0]["rx"])
        self.assertEqual(report["traffic"][1]["rx"], 0)
        self.assertEqual(source.read()["history"][-1], (0, 0))

    def test_route_and_saved_health_stay_distinct(self):
        report = self.source().read()
        report["links"][0]["profile"] = "Other界\x1b[2J"
        report["uplinks"] = {
            "home": dict(interface="wlan0", enabled=True, connected=False)
        }
        report["decision"] = report["last_failover"] = "selection suspended"
        for width in (18, 45, 79, 100, 120):
            rows = dashboard(report, width, False)
            self.assertTrue(all(cells(line) == width for _, line in rows))
        text = "\n".join(line for _, line in dashboard(report, 79, False))
        for value in ("* wlan0  /  Other界", "OFFLINE", "RX total", "sampling"):
            self.assertIn(value, text)
        self.assertNotIn("* home", text)
        self.assertNotIn("\x1b", text)
        self.assertEqual(text.count("selection suspended"), 1)

    def test_health_charts_share_scale_and_skip_duplicate_checks(self):
        self.mock("time.time", return_value=3)
        source = self.source()
        link = dict(
            interface="wlan0",
            enabled=True,
            connected=True,
            healthy=True,
            latency_ms=30,
            loss=0,
            variation_ms=1,
        )
        self.data.update(
            last_check=1,
            uplinks={
                "home": link,
                "backup": dict(
                    link, interface="wlan1", latency_ms=163, loss=0.25, signal_dbm=-65
                ),
            },
        )
        source.read()
        report = source.read()
        self.assertEqual(report["quality"]["home"], [(30, 0, 1, None)])
        self.data["last_check"] = 2
        link.update(latency_ms=None, loss=1, healthy=False)
        report = source.read()
        self.assertEqual(
            report["quality"]["home"], [(30, 0, 1, None), (None, 1, 1, None)]
        )
        for width in (34, 45, 79, 120):
            rows = dashboard(report, width, charts=True)
            self.assertTrue(all(cells(line) == width for _, line in rows))
        text = "\n".join(line for _, line in rows)
        self.assertEqual(text.count("0–200 ms"), 2)
        self.assertIn("Loss  100.0%", text)
        self.assertIn("Signal  -65 dBm", text)
        self.assertIn("Jitter  1 ms", text)
        self.assertLessEqual(len(rows) + 2, 24)
        self.assertIn("·█", text)
        self.assertIn("FAILED", text)
        self.assertNotIn("Local interface counters", text)
        self.assertIn("Local interface counters", str(dashboard(report, 79)))

    def test_interface_bars_compare_both_directions_with_one_peak(self):
        report = self.source().read()
        report["traffic"][0].update(rx=1024, tx=512)
        report["traffic"][1].update(rx=0, tx=None)
        lines = [line for _, line in dashboard(report, 120)]
        self.assertTrue(all(cells(line) == 120 for line in lines))
        first = next(i for i, line in enumerate(lines) if "Interface" in line) + 1
        self.assertIn("1.0 KiB ██████████", lines[first])
        self.assertIn("512 B █████░░░░░", lines[first])
        self.assertIn("0 B ░░░░░░░░░░", lines[first + 1])
        self.assertNotIn("░", str(dashboard(report, 79)))

    def test_client_list_matches_associations_and_tracks_client_direction(self):
        source = self.source()
        self.data["ap"] = dict(
            interface="nxap0", connected=True, gateway="10.42.0.1/24"
        )
        self.data["links"].append(dict(device="nxap0", ipv4="10.42.0.1/24"))
        self.mock("nexus.services.traffic.time.monotonic", side_effect=[1, 3, 5, 7])
        mac = "02:00:00:0a:ab:01"

        def dump(t, rx, tx):
            return f"""Station {mac} (on nxap0)
 signal: -54 [-50, -55] dBm
 rx bytes: {rx}
 tx bytes: {tx}
 connected time: {t} seconds
Station 02:00:00:0a:ab:02 (on nxap0)
Station 02:00:00:0a:ab:03 (on nxap0)
Station 02:00:00:0a:ab:04 (on nxap0)
 associated: no"""

        self.mock(
            "nexus.network.access_point.run",
            side_effect=[dump(60, 0, 100), dump(62, 200, 500), dump(1, 300, 700), ""],
        )
        self.mock(
            "nexus.network.lan.run",
            return_value=json.dumps(
                [
                    dict(dst="10.42.0.7", lladdr=mac, state=["STALE"]),
                    dict(dst="10.42.0.8", lladdr=mac, state=["REACHABLE"]),
                    dict(dst="10.42.0.9", lladdr="02:00:00:0a:ab:04", state=["STALE"]),
                ]
            ),
        )
        self.assertIsNone(source.read()["clients"][0]["up"])
        report = source.read()
        self.assertEqual(len(report["clients"]), 3)
        self.assertNotIn(mac, str(report))
        short = str(dashboard(report, 79, False))
        for width in (79, 120, 150, 268):
            for details in (False, True):
                rows = dashboard(report, width, details)
                titles = [line for style, line in rows if style == "section"]
                self.assertEqual(
                    [
                        name
                        for line in titles
                        for name in ("WAN", "TRAFFIC", "LAN / AP", "CLIENTS")
                        if name in line
                    ],
                    ["TRAFFIC", "WAN", "LAN / AP"],
                )
                wan = next(i for i, (_, line) in enumerate(rows) if "WAN" in line)
                lan = next(i for i, (_, line) in enumerate(rows) if "LAN / AP" in line)
                self.assertIn("eth0", rows[wan - 1][1])
                self.assertGreater(lan, wan + 1)
                header = next(i for i, (style, _) in enumerate(rows) if style == "bar")
                self.assertIn("CLIENTS", rows[header][1])
                self.assertGreater(header, lan)
                if not details and width >= 120:
                    self.assertEqual(header, lan + 1)
        self.assertIn("0A:AB:03", short)
        self.assertIn("↓ Download", short)
        self.assertIn("↑ Upload", short)
        self.assertIn("00:01:02", short)
        self.assertIn("0A:AB:03", dashboard(report, 79, False)[-2][1])
        text = str(dashboard(report, 79, clients=True))
        for value in (
            "0A:AB:03",
            "10.42.0.8",
            "00:01:02",
            "-54 dBm",
            "200 B/s",
            "100 B/s",
        ):
            self.assertIn(value, text)
        self.assertNotIn("10.42.0.9", text)
        self.assertEqual(report["clients"][0]["down"], 200)
        self.assertIsNone(source.read()["clients"][0]["down"])
        self.assertIn(
            "No Wi-Fi clients", str(dashboard(source.read(), 79, clients=True))
        )

    def test_client_scrolling_preserves_header_and_bottom_border(self):
        rows = [
            ("section", "traffic"),
            ("bar", "CLIENTS"),
            *(("normal", str(i)) for i in range(5)),
            ("section", "bottom"),
        ]
        page, offset, count, total = viewport(rows, 5, 100)
        self.assertEqual((offset, count, total), (3, 2, 5))
        self.assertEqual(page, rows[:2] + rows[-3:])
        self.assertEqual(viewport(rows, 10, 3)[0], rows)
        self.assertEqual(viewport(rows, 2, 2)[0], rows[2:4])

    def test_client_access_unavailable_keeps_dashboard(self):
        self.data["ap"] = dict(
            interface="nxap0", connected=True, gateway="10.42.0.1/24", client_count=1
        )
        self.data["links"].append(dict(device="nxap0", ipv4="10.42.0.1/24"))
        self.mock("nexus.network.access_point.run", side_effect=PermissionError())
        report = self.source().read()
        self.assertIn("Clients 1", str(dashboard(report, 79)))
        self.assertIn("unavailable", str(dashboard(report, 79, clients=True)))

    def test_replaced_ap_does_not_reuse_client_counters(self):
        self.data["ap"] = dict(
            interface="nxap0", connected=True, gateway="10.42.0.1/24"
        )
        self.data["links"].append(dict(device="nxap0", ipv4="10.42.0.1/24"))
        self.mock(
            "nexus.services.traffic.counters",
            side_effect=[{"nxap0": (7, 0, 0)}, {"nxap0": (8, 100, 200)}],
        )
        self.mock("nexus.services.traffic.neighbors", return_value=[])
        self.mock(
            "nexus.services.traffic.stations",
            side_effect=[
                [{"mac": "02:00:00:00:00:01", "tx bytes": n}] for n in (1, 200)
            ],
        )
        source = Traffic()
        source.read()
        self.assertIsNone(source.read()["clients"][0]["down"])

    def test_details_and_resize_do_not_collect_more_samples(self):
        source = Mock()
        source.read.return_value = self.source().read()
        screen = Mock()
        screen.getmaxyx.side_effect = [
            (24, 80),
            (24, 80),
            (24, 80),
            (24, 120),
            (8, 40),
            (8, 40),
        ]
        screen.getch.side_effect = [
            ord("c"),
            ord("g"),
            ord("d"),
            curses.KEY_END,
            curses.KEY_HOME,
            ord("q"),
        ]
        with patch("curses.curs_set"), patch("curses.has_colors", return_value=False):
            interactive(screen, source, 300)
        self.assertIn("Route   1.1.1.1", str(screen.addstr.call_args_list))
        self.assertIn("Newest samples", str(screen.addstr.call_args_list))
        self.assertIn("CLIENTS", str(screen.addstr.call_args_list))
        source.read.assert_called_once()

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

    def test_wide_terminal_layout_and_stale_health(self):
        report = self.source().read()
        report["traffic"][0].update(ipv4="100.108.148.100/32", rx=1024, tx=512)
        report["last_check"] = 1
        rows = dashboard(report, 150)
        lines = [s for _, s in rows]
        i = next(i for i, s in enumerate(lines) if "Interface" in s)
        header, first = lines[i : i + 2]
        self.assertIn("STALE", "".join(lines))
        self.assertIn("100.108.148.100/32", first)
        self.assertEqual(header.index("IPv4"), first.index("100.108.148.100/32"))
        self.assertEqual(header.index("RX/s") + 4, first.index("1.0 KiB") + 7)
        screen = Mock()
        screen.getmaxyx.return_value = (78, 270)
        screen.getch.return_value = ord("q")
        with patch("curses.curs_set"), patch("curses.has_colors", return_value=False):
            interactive(screen, Mock(read=Mock(return_value=report)), 2)
        self.assertEqual(screen.addstr.call_args_list[0].args[1], 60)
        self.assertTrue(
            all(
                60 <= c.args[1] and c.args[1] + cells(c.args[2]) <= 210
                for c in screen.addstr.call_args_list
            )
        )

    def test_stale_accounts_for_long_intervals_and_clock_changes(self):
        report = self.source().read()
        report.update(last_check=1000, monitoring_interval=300)
        for now, expected in ((1200, False), (1601, True), (950, True)):
            with self.subTest(now=now), patch("time.time", return_value=now):
                self.assertEqual("STALE" in str(dashboard(report, 120)), expected)

    def test_system_panel_uses_intervals_and_scales_to_terminal(self):
        with (
            patch(
                "nexus.services.resources.cpu_ticks",
                side_effect=[
                    {"cpu": Ticks(5, 20), "cpu0": Ticks(5, 20)},
                    {"cpu": Ticks(15, 50), "cpu0": Ticks(15, 50)},
                    {"cpu": Ticks(18, 57), "cpu0": Ticks(18, 57), "cpu2": Ticks(1, 1)},
                ],
            ),
            patch("nexus.services.resources.memory", return_value=(3 << 30, 8 << 30)),
        ):
            source = self.source()
            first = source.read()
            report = source.read()
        self.assertEqual(first["cpu"]["cpu"], 25)
        self.assertEqual(report["cpu"], {"cpu": 30, "cpu0": 30, "cpu2": None})
        for width in (18, 35, 50, 79, 120, 150, 268):
            for details in (False, True):
                rows = dashboard(report, width, details)
                self.assertTrue(all(cells(line) == width for _, line in rows))
                self.assertIn("SYSTEM", rows[0][1])
                self.assertIn("30.0%", rows[1][1])
                self.assertIn("37.5%", rows[2][1])
                if width >= 79:
                    self.assertIn("3.0 GiB / 8.0 GiB", rows[2][1])
                    self.assertIn("ROUTER", rows[4 if details else 3][1])
        self.assertNotIn("SYSTEM", str(dashboard(report, 120, clients=True)))
        self.assertNotIn("SYSTEM", str(dashboard(report, 120, charts=True)))
