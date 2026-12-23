import json
import subprocess

from support import Isolated, Routes, uid

from nexus import system
from nexus.installation import installer
from nexus.network import access_point, health, interfaces, routing, wireless

COMBO = """valid interface combinations:
    * #{ managed, P2P-client } <= 2,
      #{ AP } <= 1, #{ P2P-device } <= 1,
      total <= 3, #channels <= 1
"""


class WirelessTests(Isolated):
    def test_capabilities(self):
        self.assertTrue(wireless.supports(COMBO, 2, 1))
        self.assertFalse(wireless.supports(COMBO, 3, 1))
        self.assertFalse(
            wireless.supports(COMBO.replace("managed, P2P-client", "P2P-client"), 1, 1)
        )
        self.assertFalse(
            wireless.supports(COMBO.replace("total <= 3", "total <= 2"), 2, 1)
        )
        self.assertIsNone(wireless.supports("no data", 1, 1))

    def test_nmcli_preserves_spaces_in_profile_names_and_scan_results(self):
        proc = self.mock(
            "subprocess.run",
            return_value=subprocess.CompletedProcess([], 0, " Office  \n", ""),
        )
        self.assertEqual(
            system.run("nmcli", "-g", "connection.id", "con", "show"), " Office  "
        )
        proc.return_value.stdout = "2437 MHz:6:45:Lab  \n"
        self.assertEqual(wireless.scan("wlan0"), {"Lab  ": [(("bg", 6), 45)]})

    def test_scan_by_band(self):
        self.mock(
            "nexus.network.wireless.maybe",
            return_value="2437 MHz:6:45:Lab:2\n5955 MHz:1:50:Wrong\n5180 MHz:36:80:Office",
        )
        self.assertEqual(
            wireless.scan("wlan0"),
            {"Lab:2": [(("bg", 6), 45)], "Office": [(("a", 36), 80)]},
        )

    def test_releasing_p2p_requires_opt_in(self):
        run = self.mock(
            "nexus.network.interfaces.run",
            side_effect=RuntimeError("Device or resource busy"),
        )
        with self.assertRaisesRegex(RuntimeError, "busy"):
            interfaces.bring_up(self.c)
        self.assertEqual(run.call_count, 1)

    def test_p2p_retry(self):
        self.c.release_p2p = True
        self.mock("time.sleep")
        body = "phy#0\n Interface wlan0\n Interface nxwan0\n Interface nxap0\n Unnamed/non-netdev interface\n wdev 0xa5\n addr 00:11:22:33:44:55\n type P2P-device"
        run = self.mock(
            "nexus.network.interfaces.run",
            side_effect=[RuntimeError("Device or resource busy"), body, "", "", "", ""],
        )
        interfaces.bring_up(self.c)
        self.assertIn(
            ("iw", "wdev", "0xa5", "del"), [c.args for c in run.call_args_list]
        )

    def test_changed_ifindex(self):
        idx = self.tmp / "idx"
        idx.write_text("41")
        interfaces.marker("nxwan0").write_text("40")
        self.mock("nexus.network.interfaces.index", return_value=idx)
        self.mock("nexus.network.interfaces.active", return_value="")
        cmd = self.mock("nexus.network.interfaces.run")
        interfaces.disconnect(self.c, self.c.uplinks["mobile"])
        cmd.assert_not_called()
        with self.assertRaisesRegex(RuntimeError, "Unowned"):
            interfaces.prepare(self.c, "nxwan0")

    def test_stale_profile(self):
        self.mock("nexus.network.interfaces.active", return_value="")
        self.mock("nexus.network.interfaces.maybe", return_value="")
        with self.assertRaisesRegex(RuntimeError, "profile missing"):
            interfaces.activate(self.c, self.c.ap, ("bg", 6))

    def test_missing_radio(self):
        self.mock("nexus.network.wireless.maybe", return_value="")
        with self.assertRaisesRegex(RuntimeError, "radio unavailable"):
            wireless.check_radio(self.c, True)

    def test_ap_without_primary(self):
        self.mock("nexus.network.access_point.active", return_value="")
        self.mock("nexus.network.access_point.check_subnet")
        self.mock(
            "nexus.network.access_point.addresses",
            return_value=[self.c.ap.gateway],
        )
        activate = self.mock("nexus.network.access_point.activate")
        access_point.reconcile_ap(self.c)
        activate.assert_called_once_with(self.c, self.c.ap, ("bg", 6))

    def test_same_ap_address_with_wrong_prefix_requires_repair(self):
        self.mock(
            "nexus.network.access_point.active",
            side_effect=lambda dev: uid(3) if dev == self.c.ap.interface else "",
        )
        self.mock("nexus.network.access_point.channel", return_value=("bg", 6))
        self.mock(
            "nexus.network.routing.maybe",
            return_value=json.dumps(
                [
                    {
                        "addr_info": [
                            {"scope": "global", "local": "10.42.0.1", "prefixlen": 16}
                        ]
                    }
                ]
            ),
        )
        self.mock("nexus.network.access_point.check_subnet")
        self.mock("nexus.network.access_point.disconnect")
        activate = self.mock("nexus.network.access_point.activate")
        with self.assertRaisesRegex(RuntimeError, "gateway"):
            access_point.reconcile_ap(self.c)
        activate.assert_called_once()

    def test_fixed_channel_is_reserved_before_ap_starts(self):
        self.c.ap.sync = False
        mobile = self.c.uplinks["mobile"]
        self.mock("nexus.network.interfaces.active", return_value="")
        self.mock("nexus.network.interfaces.check_radio")
        scan = self.mock(
            "nexus.network.interfaces.available",
            return_value=[(("a", 44), 90), (("bg", 6), 50)],
        )
        self.assertEqual(interfaces.connection_radio(self.c, mobile, {}), ("bg", 6))
        scan.return_value = [(("a", 44), 90)]
        with self.assertRaisesRegex(RuntimeError, "Channel mismatch"):
            interfaces.connection_radio(self.c, mobile, {})
        self.c.ap.enabled = False
        self.assertEqual(interfaces.connection_radio(self.c, mobile, {}), ("a", 44))

    def test_secondary_channel_when_primary_absent(self):
        self.mock(
            "nexus.network.access_point.active",
            side_effect=lambda d: uid(2) if d == "nxwan0" else "",
        )
        self.mock("nexus.network.access_point.channel", return_value=("a", 36))
        self.assertEqual(access_point.choose_radio(self.c), ("a", 36))
        self.c.ap.sync = False
        with self.assertRaisesRegex(RuntimeError, "conflicts"):
            access_point.choose_radio(self.c)

    def test_client_signals(self):
        self.mock("nexus.network.access_point.active", return_value=uid(3))
        self.mock(
            "nexus.network.access_point.run",
            return_value="Station 02:00:00:00:00:01 (on nxap0)\n signal: -49 dBm\nStation 02:00:00:00:00:02",
        )
        self.assertEqual(
            [v["signal_dbm"] for v in access_point.clients(self.c)], [-49, None]
        )

    def test_overlap(self):
        self.mock(
            "nexus.network.routing.run",
            return_value=json.dumps([{"dst": "10.42.0.0/16", "dev": "docker0"}]),
        )
        with self.assertRaisesRegex(RuntimeError, "overlaps"):
            routing.check_subnet(self.c)

    def test_duplicate_install(self):
        self.mock("shutil.which", return_value=True)
        self.mock("nexus.installation.installer.maybe", return_value="unit")
        with self.assertRaisesRegex(RuntimeError, "Existing"):
            installer.plan(None)

    def test_primary_discovery(self):
        self.mock(
            "nexus.installation.installer.maybe",
            return_value="eth0:ethernet:connected\nwlan2:wifi:connected\nwlan3:wifi:connected",
        )
        with self.assertRaisesRegex(RuntimeError, "primary"):
            installer.primary_device(None)
        self.assertEqual(installer.primary_device("wlan3"), "wlan3")

    def test_command_redaction(self):
        cmd = self.mock(
            "subprocess.run",
            return_value=subprocess.CompletedProcess(
                [], 1, "", "Secrets were required. SECRET"
            ),
        )
        with self.assertRaisesRegex(RuntimeError, "Secrets") as error:
            system.run("nmcli", "-w", "25", "connection", "up")
        self.assertNotIn("SECRET", str(error.exception))
        self.assertNotIn("shell", cmd.call_args.kwargs)


class HealthTests(Routes):
    def test_local_replies_cannot_prove_internet_connectivity(self):
        self.c.monitoring.targets = [
            "192.0.2.3",
            "127.0.0.1",
            "10.42.0.1",
            "10.42.0.8",
            "169.254.1.2",
            "1.1.1.1",
        ]
        self.mock("nexus.network.health.routes", return_value=self.rr)
        self.mock("nexus.network.health.addresses", return_value=["192.0.2.3"])
        probe = self.mock(
            "nexus.network.health.probe",
            side_effect=lambda dev, ip: None if ip == "1.1.1.1" else 1,
        )
        report = health.measure(self.c, {"home": self.c.primary})
        self.assertEqual(report["home"], ([None] * 6, 1))
        self.assertEqual(probe.call_count, 2)

    def test_neighbor_on_wan_is_not_an_internet_target(self):
        self.c.monitoring.targets = ["192.0.2.95", "1.1.1.1"]
        self.mock("nexus.network.health.routes", return_value=self.rr)
        self.mock("nexus.network.health.addresses", return_value=["192.0.2.3/24"])
        self.mock("nexus.network.health.probe", return_value=2)
        self.assertEqual(
            health.measure(self.c, {"home": self.c.primary})["home"], ([None, 2], 2)
        )

    def test_gateway_reply_cannot_prove_internet_connectivity(self):
        gateway = self.rr[0]["gateway"]
        self.c.monitoring.targets = [gateway, "1.1.1.1"]
        self.mock("nexus.network.health.routes", return_value=self.rr)
        self.mock("nexus.network.health.addresses", return_value=["192.0.2.3"])
        probe = self.mock(
            "nexus.network.health.probe",
            side_effect=lambda dev, ip: 7 if ip == gateway else None,
        )
        report = health.measure(self.c, {"home": self.c.primary})
        self.assertEqual(report["home"], ([None, None], 7))
        self.assertEqual(probe.call_count, 2)

    def test_one_ping_timeout_does_not_discard_the_health_cycle(self):
        self.mock("nexus.network.health.routes", return_value=self.rr)
        self.mock("nexus.network.health.addresses", return_value=["192.0.2.3"])

        def reply(args, **kwargs):
            if args[4] == "wlan0" and args[-1] != self.c.monitoring.targets[1]:
                raise subprocess.TimeoutExpired(args, kwargs["timeout"])
            return subprocess.CompletedProcess(args, 0, "time=7.5 ms", "")

        calls = self.mock("subprocess.run", side_effect=reply)
        report = health.measure(self.c, self.c.uplinks)
        self.assertEqual(report["home"], ([None, 7.5], None))
        self.assertEqual(report["mobile"], ([7.5, 7.5], 7.5))
        self.assertTrue(
            all(call.kwargs["timeout"] <= 5 for call in calls.call_args_list)
        )

    def test_single_link_probes(self):
        self.devices.pop("nxwan0")
        self.mock("nexus.network.health.routes", return_value=self.rr)
        self.mock("nexus.network.health.addresses", return_value=["192.0.2.3"])
        self.mock(
            "nexus.network.health.probe",
            side_effect=lambda dev, t: None if t == "1.1.1.1" else 12,
        )
        report = health.measure(self.c, self.c.uplinks)
        self.assertEqual(report["home"], ([None, 12], 12))
        self.assertEqual(report["mobile"], ([None, None], None))
        self.assertEqual(health.metrics([report["home"][0]])["loss"], 0.5)

    def test_connection_states(self):
        self.mock("nexus.network.health.routes", return_value=self.rr)
        self.mock("nexus.network.health.addresses", return_value=["192.0.2.5"])
        self.mock("nexus.network.health.lookup", return_value=self.rr[0])
        self.mock("nexus.network.health.maybe", return_value="signal: -45 dBm")
        self.mock("nexus.network.health.channel", return_value=("bg", 6))
        self.mock("nexus.network.health.available", return_value=[(("bg", 6), 45)])
        self.devices.pop("nxwan0")
        result = health.describe(self.c)
        self.assertTrue(result["mobile"]["available"])
        self.assertFalse(result["mobile"]["connected"])
        self.assertIsNone(result["mobile"]["healthy"])
        self.assertEqual(result["home"]["signal_dbm"], -45)
        self.assertTrue(result["home"]["active"])
