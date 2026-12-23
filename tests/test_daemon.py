"""Service-level acceptance tests with a fake subprocess boundary."""

import json
import subprocess
from pathlib import Path

from support import Isolated, uid

from nexus import router
from nexus.core import state
from nexus.core.config import Config
from nexus.network import routing
from nexus.services import status, switching


class DaemonTests(Isolated):
    def setUp(self):
        super().setUp()
        self.devices = {"wlan0": uid(1), "nxwan0": uid(2), "nxap0": uid(3)}
        self.defaults = [
            {"dev": "wlan0", "gateway": "192.0.2.1", "metric": 600},
            {"dev": "nxwan0", "gateway": "198.51.100.1", "metric": 20900},
        ]
        self.offline = set()
        self.mock("subprocess.run", side_effect=self.execute)
        self.mock("nexus.router.HEALTH", self.tmp / "health.json")
        self.worker = router.Monitor()

    def execute(self, argv, **kwargs):
        def ok(value):
            return subprocess.CompletedProcess(
                argv, 0, value if isinstance(value, str) else json.dumps(value), ""
            )

        if argv[0] == "ping":
            if argv[4] in self.offline:
                return subprocess.CompletedProcess(argv, 1, "", "")
            return ok("time=15.2 ms" if argv[4] == "wlan0" else "time=45.8 ms")
        if argv[:4] == ("ip", "-j", "-4", "route"):
            if argv[4] == "show":
                return ok(self.defaults)
            best = min(self.defaults, key=lambda r: r["metric"])
            return ok([best] if not best.get("type") else [])
        if argv[:3] == ("ip", "-4", "route"):
            row = {"protocol": 177, "metric": 77}
            if "unreachable" in argv:
                row["type"] = "unreachable"
            else:
                row.update(dev=argv[8], gateway=argv[6])
            if argv[3] == "add":
                self.defaults.append(row)
            else:
                self.defaults.remove(row)
            return ok("")
        if argv[:4] == ("ip", "-j", "-4", "address"):
            return ok(
                [
                    {
                        "addr_info": [
                            {
                                "scope": "global",
                                "prefixlen": 24,
                                "local": self.c.ap.gateway.split("/")[0]
                                if argv[-1] == "nxap0"
                                else "192.0.2.9",
                            }
                        ]
                    }
                ]
            )
        if argv[:3] == ("nmcli", "-g", "GENERAL.CON-UUID"):
            return ok(self.devices.get(argv[-1], ""))
        if argv[:2] == ("iw", "dev"):
            if argv[-1] == "dump":
                return ok("Station 02:00:00:00:00:03 (on nxap0)\n signal: -44 dBm")
            return ok("wiphy 0\n channel 6 (2437 MHz)\n signal: -50 dBm")
        if argv[:2] == ("iw", "phy"):
            return ok(
                "valid interface combinations:\n * #{ managed } <= 2, #{ AP } <= 1, total <= 3, #channels <= 1"
            )
        if "FREQ,CHAN,SIGNAL,SSID" in argv:
            return ok("2437 MHz:6:60:Phone")
        self.fail(f"Unexpected system command {argv}")

    def tick(self, t):
        with state.locked() as st:
            return self.worker.tick(st.config, t)

    def test_vpn_change_does_not_restart_wan_loss_confirmation(self):
        self.tick(0)
        self.offline.add("wlan0")
        self.assertEqual(self.tick(5)["active"], "home")
        self.c.vpn.enabled = True
        state.save(self.st)
        self.assertEqual(self.tick(10)["active"], "mobile")

    def test_history_tracks_measurements_independently_per_link(self):
        self.tick(0)
        self.c.uplinks["mobile"].ssid = "NewPhone"
        self.c.primary.priority = 12
        state.save(self.st)
        self.tick(5)
        self.assertEqual(len(self.worker.history["home"]), 2)
        self.assertEqual(len(self.worker.history["mobile"]), 1)
        self.c.monitoring.targets = ["9.9.9.9", "1.1.1.1"]
        state.save(self.st)
        self.tick(10)
        self.assertEqual(len(self.worker.history["home"]), 1)

    def test_two_rounds_and_recovery(self):
        report = self.tick(0)
        self.assertEqual(report["active"], "home")
        self.assertEqual(report["ap"]["client_count"], 1)
        self.offline.add("wlan0")
        self.assertEqual(self.tick(5)["active"], "home")
        report = self.tick(10)
        self.assertEqual(report["active"], "mobile")
        self.assertEqual(report["uplinks"]["mobile"]["metric"], 77)
        self.assertEqual(report["uplinks"]["mobile"]["default_metric"], 20900)
        self.offline.clear()
        for i in range(3, 10):
            report = self.tick(i * 5)
        self.assertEqual(report["active"], "home")
        self.assertEqual(len(self.defaults), 2)
        self.assertTrue(report["ap"]["connected"])

    def test_persisted_manual_emergency_fallback(self):
        switching.switch("mobile")
        self.assertEqual(self.tick(0)["active"], "mobile")
        self.offline.add("nxwan0")
        self.tick(5)
        self.assertEqual(self.tick(10)["active"], "home")
        self.offline.clear()
        self.worker = router.Monitor()
        self.assertEqual(self.tick(15)["active"], "mobile")
        self.assertEqual(status.uplink_status()["manual"], "mobile")

    def test_strict_does_not_fall_back(self):
        switching.switch("mobile", strict=True)
        self.offline.add("nxwan0")
        self.assertIsNone(self.tick(0)["active"])
        self.assertEqual(routing.owned(self.defaults), {"type": "unreachable"})
        self.offline.clear()
        self.assertEqual(self.tick(5)["active"], "mobile")

    def test_vpn_suspends_policy(self):
        switching.switch("mobile")
        self.defaults.append(dict(dev="tun0", metric=10))
        report = self.tick(0)
        self.assertIn("suspended", report["decision"])
        self.assertIsNone(report["active"])
        self.assertIsNone(routing.owned(self.defaults))
        self.assertTrue(any(r["dev"] == "tun0" for r in self.defaults))

    def test_service_publication_and_stop(self):
        self.mock("time.sleep", side_effect=KeyboardInterrupt())
        with self.assertRaises(KeyboardInterrupt):
            router.monitor()
        self.assertEqual(status.snapshot()["active"], "home")
        self.assertEqual(
            status.snapshot()["monitoring_interval"], self.c.monitoring.interval
        )
        switching.switch("mobile")
        disconnect = self.mock("nexus.router.disconnect")
        router.stop()
        self.assertIsNone(routing.owned(self.defaults))
        self.assertEqual(
            [call.args[1].uuid for call in disconnect.call_args_list], [uid(2), uid(3)]
        )

    def test_invalid_snapshot_is_ignored(self):
        for bad in (
            {"ap": None},
            {"uplinks": []},
            {"uplinks": {"home": None}},
            {"timestamp": "yesterday"},
            {"monitoring_interval": "5"},
        ):
            status.HEALTH.write_text(json.dumps(bad))
            self.assertEqual(status.snapshot(), {})

    def test_incompatible_cache_cannot_break_watch_or_status(self):
        report = self.tick(0)
        link = report["uplinks"]["home"]
        for patch in (
            {"timestamp": 10**90},
            {"monitoring_interval": 999999},
            {"target": []},
            {"ap": {"interface": []}},
            {"decision": 7},
            {"active": []},
            {"last_check": "old"},
            *(
                {"uplinks": {"home": row}}
                for row in (
                    {"interface": "wlan0"},
                    link | {"loss": "?"},
                    link | {"healthy": []},
                    link | {"signal_dbm": -40.5},
                    link | {"latency_ms": float("nan")},
                    link | {"ipv4": [42]},
                )
            ),
        ):
            with self.subTest(fields=list(patch)):
                status.HEALTH.write_text(json.dumps(report | patch))
                self.assertFalse(bool(status.snapshot()))

    def test_public_example(self):
        path = Path(__file__).resolve().parents[1] / "docs/config.example.json"
        self.assertEqual(
            Config.parse(json.loads(path.read_text())).routing.mode, "auto"
        )

    def test_status_text_contains_effective_path_and_metrics(self):
        import contextlib
        import io

        from nexus.cli.output import status_text

        report = self.tick(0)
        report.update(
            version="0.2.0",
            service="active",
            boot="enabled",
            path="via test",
            last_check=report["timestamp"],
            links=[],
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status_text(report)
        for term in (
            "LabAP",
            "home",
            "mobile",
            "20900",
            "RTT",
            "variation",
            "0.0%",
            "2437 MHz",
            "clients 1",
            "Last check",
        ):
            self.assertIn(term, out.getvalue())
