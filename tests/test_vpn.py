"""Only fixtures or mocked OS boundaries, including all package operations."""

import io
import json
import subprocess
from dataclasses import asdict
from unittest.mock import patch

from support import Isolated

from nexus import cli
from nexus.core import state
from nexus.core.config import Config
from nexus.vpn import client, network
from nexus.vpn import service as vpn
from nexus.vpn import tailscale as ts

STATUS = {
    "BackendState": "Running",
    "Version": "1.106.6",
    "Self": {"HostName": "router", "ID": "node1"},
    "CurrentTailnet": {"Name": "test.invalid"},
    "TailscaleIPs": ["100.64.0.5", "fd7a:115c:a1e0::5"],
    "Peer": {
        "one": {
            "HostName": "a",
            "Online": True,
            "Active": True,
            "CurAddr": "192.0.2.1:1234",
            "Relay": "fra",
        },
        "two": {"HostName": "b", "Online": True, "Active": True, "Relay": "lhr"},
        "three": {"HostName": "c", "Online": False, "Relay": "lhr"},
    },
}


class VPNTests(Isolated):
    def setUp(self):
        super().setUp()
        self.mock("platform.release", return_value="6.8-generic")
        self.mock("sys.stdout", new_callable=io.StringIO)
        self.mock("nexus.vpn.network.read", return_value=None)
        self.mock("nexus.vpn.tailscale.installed", return_value=True)
        self.mock("nexus.vpn.tailscale.daemon", return_value="active")
        self.data = dict(STATUS)
        self.mock("nexus.vpn.tailscale.status", return_value=self.data)
        self.prefs = {
            "advertise-routes": "192.168.91.0/24",
            "advertise-exit-node": False,
            "exit-node": "",
            "ssh": False,
            "accept-dns": False,
            "accept-routes": False,
        }
        self.mock("nexus.vpn.tailscale.prefs", return_value=self.prefs)
        self.mock("nexus.vpn.tailscale.netcheck", return_value={})
        self.mock("nexus.vpn.network.active", return_value=self.c.ap.uuid)
        self.mock("nexus.vpn.network.forwarding", return_value=True)
        self.mock("nexus.vpn.network.firewall", return_value=True)
        self.table = []
        self.mock(
            "nexus.vpn.network.rows",
            side_effect=lambda *args: [
                {"addr_info": [{"local": "10.42.0.1", "prefixlen": 24}]}
            ]
            if "addr" in args
            else self.table,
        )

        def run(*args, **kwargs):
            if args[:2] == ("tailscale", "set"):
                self.prefs["advertise-routes"] = args[-1].split("=")[1]

        self.run_cmd = self.mock("nexus.vpn.tailscale.run", side_effect=run)

    def test_migration(self):
        old = asdict(self.c)
        del old["vpn"]
        self.assertFalse(Config.parse(old).vpn.enabled)
        for key, value in (
            ("enabled", 1),
            ("exit_node", True),
            ("provider", "custom"),
            ("accept_dns", True),
        ):
            with self.assertRaises(RuntimeError):
                Config.parse(old | {"vpn": {key: value}})

    def test_missing(self):
        ts.installed.return_value = False
        self.assertFalse(vpn.info()["installed"])
        with self.assertRaises(RuntimeError):
            vpn.connection("up")
        install = self.mock("nexus.vpn.tailscale.install")
        vpn.install()
        install.assert_called_once()
        self.assertTrue(state.read().vpn_package)
        self.run_cmd.assert_called_once_with(
            "systemctl", "enable", "--now", "tailscaled"
        )

    def test_external(self):
        vpn.install()
        vpn.connection("up")
        vpn.uninstall(False)
        with self.assertRaises(RuntimeError):
            vpn.uninstall(True)
        self.run_cmd.assert_not_called()

    def test_daemon(self):
        ts.daemon.return_value = "inactive"
        vpn.install()
        self.run_cmd.assert_called_once_with("systemctl", "start", "tailscaled")

    def test_states(self):
        for backend, auth in (
            ("Running", "Authenticated"),
            ("Stopped", "Authenticated"),
            ("NeedsLogin", "Logged out"),
            ("NeedsMachineAuth", "Approval pending"),
            ("Offline", None),
        ):
            self.data["BackendState"] = backend
            self.assertEqual(vpn.info()["authentication"], auth)

    def test_peer_paths(self):
        self.assertEqual(
            [p["path"] for p in ts.peers(self.data)], ["direct", "DERP lhr", None]
        )
        self.assertEqual(vpn.info()["online_peers"], 2)
        self.assertEqual(cli.main(["vpn", "peers", "--offline", "--json"]), 0)
        self.assertEqual(cli.main(["vpn", "ip", "--6"]), 0)
        self.assertIsNone(vpn.info()["approval"])

    def test_managed(self):
        for enabled in (True, True, False, False):
            vpn.routes(enabled)
            self.assertEqual(bool(state.read().vpn_route), enabled)
            self.assertFalse(state.read().config.vpn.enabled)
            self.assertIn("192.168.91.0/24", self.prefs["advertise-routes"])
        self.assertEqual(self.run_cmd.call_count, 2)
        self.assertEqual(self.prefs["advertise-routes"], "192.168.91.0/24")

    def test_route_save_failure_restores_preferences_and_ownership(self):
        for enable in (True, False):
            if not enable:
                vpn.routes(True)
            saved = state.read()
            before = self.prefs.copy()
            with (
                patch.object(state, "save", side_effect=OSError("disk full")),
                self.assertRaisesRegex(OSError, "disk full"),
            ):
                vpn.routes(enable)
            self.assertEqual(self.prefs, before)
            self.assertEqual(state.read(), saved)

    def test_failed_route_save_does_not_overwrite_concurrent_changes(self):
        def fail(st):
            self.prefs["advertise-routes"] = "192.168.33.0/24"
            raise OSError("disk full")

        with (
            patch.object(state, "save", side_effect=fail),
            self.assertRaisesRegex(RuntimeError, "verify|review|inspect"),
        ):
            vpn.routes(True)
        self.assertEqual(self.prefs["advertise-routes"], "192.168.33.0/24")
        self.run_cmd.assert_called_once()

    def test_existing_route(self):
        self.prefs["advertise-routes"] = "10.42.0.0/24"
        vpn.routes(True)
        vpn.routes(False)
        self.run_cmd.assert_not_called()

    def test_switched_identity(self):
        vpn.routes(True)
        self.data["Self"] = {"ID": "other"}
        with self.assertRaises(RuntimeError):
            vpn.routes(False)

    def test_conflicts(self):
        for dev in ("wlan0", "eth0", "docker0", "tailscale0"):
            self.table = [{"dst": "10.42.0.0/16", "dev": dev}]
            with self.assertRaises(RuntimeError):
                vpn.routes(True)
        for gateway in ("10.24.34.99/24", "172.30.92.41/20", "10.101.67.29/24"):
            self.c.ap.gateway = gateway
            state.save(self.st)
            with self.assertRaisesRegex(RuntimeError, "Live AP"):
                vpn.routes(True)
        self.run_cmd.assert_not_called()

    def test_invalid_lan(self):
        for ip in ("bad", "0.0.0.0/0", "::/0", "8.8.8.1/24"):
            with self.assertRaises((ValueError, RuntimeError)):
                network.lan({"gateway": ip})
        with patch.object(vpn, "context", return_value=({}, {})):
            self.assertIsNone(vpn.info()["lan"])

    def test_forwarding_firewall(self):
        for func in (network.forwarding, network.firewall):
            func.return_value = False
            with self.assertRaises(RuntimeError):
                vpn.routes(True)
            func.return_value = True
        self.run_cmd.assert_not_called()

    def test_doctor_checks_current_path_and_health_before_passing_wan(self):
        self.table = [{"dev": "wlan0"}]
        self.mock("time.time", return_value=1000)
        link = dict(
            interface="wlan0", healthy=True, enabled=True, connected=True, active=True
        )
        report = dict(timestamp=990, active="home", uplinks={"home": link})
        cached = self.mock("nexus.vpn.service.snapshot")
        for update, expected in (
            ({}, "PASS"),
            ({"timestamp": 1}, "UNKNOWN"),
            ({"active": "other"}, "WARN"),
            ({"uplinks": {"home": link | {"healthy": False}}}, "WARN"),
            ({"uplinks": {"home": link | {"enabled": False}}}, "WARN"),
            ({"uplinks": {"home": link | {"healthy": None}}}, "UNKNOWN"),
        ):
            cached.return_value = report | update
            with self.subTest(update=update):
                checks = {r["check"]: r["level"] for r in vpn.doctor()}
                self.assertEqual(checks["WAN and failover"], expected)
                if "timestamp" in update:
                    self.assertEqual(
                        checks["Internet route through Nexus WAN"], "UNKNOWN"
                    )

    def test_outage_and_failover(self):
        for dev in ("wlan0", "nxwan0"):
            self.table = [{"dev": dev}]
            self.assertEqual(vpn.info()["active_wan"], dev)
        self.table = []
        self.assertIn(
            "Internet", [r["check"] for r in vpn.doctor() if r["level"] == "WARN"]
        )
        self.run_cmd.assert_not_called()

    def test_timeout_permissions_and_malformed(self):
        for failure in (PermissionError(), RuntimeError("timed out")):
            self.run_cmd.side_effect = failure
            self.assertIsNone(ts.probe("tailscale", "version"))
        for raw in ("{", "null", "[]"):
            self.assertEqual(ts.mapping(raw), {})
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("ip", 1)):
            from nexus.system import run

            with self.assertRaisesRegex(RuntimeError, "timed out"):
                run("ip")

    def test_default_gateway(self):
        self.data["BackendState"] = "Stopped"
        for key in (
            "exit-node",
            "advertise-exit-node",
            "ssh",
            "accept-routes",
            "accept-dns",
        ):
            with patch.dict(self.prefs, {key: True}), self.assertRaises(RuntimeError):
                vpn.connection("up")
        for route in ("::/0", "0.0.0.0/0"):
            with self.assertRaises(RuntimeError):
                ts.advertisements({"advertise-routes": route})
        self.run_cmd.assert_not_called()

    def test_dry_run_and_injection(self):
        for args in (
            ["routes", "enable"],
            ["logout"],
            ["up"],
            ["uninstall", "--purge"],
        ):
            self.assertEqual(cli.main(["vpn", *args, "--dry-run"]), 0)
        with self.assertRaises(RuntimeError):
            ts.ping("--help")
        self.run_cmd.assert_not_called()

    def test_preview_rejects_incompatible_host_options(self):
        with patch("sys.stderr", new_callable=io.StringIO):
            self.assertEqual(
                cli.main(["vpn", "setup", "--hostname", "lab", "--dry-run"]), 1
            )
            self.wsl()
            self.assertEqual(cli.main(["vpn", "routes", "enable", "--dry-run"]), 1)
            self.assertEqual(
                cli.main(["vpn", "up", "--hostname", "invalid name", "--dry-run"]), 1
            )
        self.run_cmd.assert_not_called()

    def test_log_redaction(self):
        for line in (
            "https://login.tailscale.com/a/demo",
            "Bearer example",
            "tskey-example",
            "password=example",
        ):
            self.assertEqual(ts.redact(line), "[redacted]")

    def test_login_timeout_and_resume(self):
        self.prefs["advertise-routes"] = ""
        self.data["BackendState"] = "NeedsLogin"
        launch = self.mock("subprocess.Popen")
        proc = launch.return_value.__enter__.return_value
        url = "https://login.tailscale.com/a/example"
        proc.communicate.side_effect = [
            subprocess.TimeoutExpired("tailscale", 1, output=url.encode()),
            (url, None),
        ]
        proc.returncode = 1
        with self.assertRaisesRegex(RuntimeError, "Login incomplete"):
            vpn.connection("up")
        self.assertFalse(state.read().config.vpn.enabled)
        self.assertNotIn(url, state.STATE.read_text())
        self.assertIn("--accept-dns=false", launch.call_args.args[0])
        proc.communicate.side_effect = None
        proc.communicate.return_value = ("", None)
        proc.returncode = 0
        ts.status.side_effect = [self.data, STATUS]
        vpn.connection("up")
        self.assertTrue(state.read().config.vpn.enabled)

    def test_down_does_not_remove_routes(self):
        vpn.routes(True)
        vpn.connection("down")
        self.assertTrue(state.read().vpn_route)
        self.run_cmd.assert_called_with("tailscale", "down")

    def test_purge_needs_second_confirmation(self):
        self.st.vpn_package = True
        state.save(self.st)
        remove = self.mock("nexus.vpn.tailscale.remove")
        with (
            patch("builtins.input", side_effect=["REMOVE", "no"]),
            self.assertRaises(RuntimeError),
        ):
            from nexus.cli.commands.vpn import execute

            execute(cli.parser().parse_args(["vpn", "uninstall", "--purge"]))
        remove.assert_not_called()
        self.assertTrue(state.read().vpn_package)

    def test_failed_readback_after_successful_route_write_restores_before(self):
        for enable in (True, False):
            if not enable:
                vpn.routes(True)
            before = self.prefs.copy()
            saved = state.read()
            writes = self.run_cmd.call_count
            failed = False

            def read():
                nonlocal failed
                if not failed and self.run_cmd.call_count > writes:
                    failed = True
                    return {}
                return self.prefs

            with (
                patch.object(ts, "prefs", side_effect=read),
                self.assertRaisesRegex(RuntimeError, "verification failed"),
            ):
                vpn.routes(enable)
            self.assertEqual(self.prefs, before)
            self.assertEqual(state.read(), saved)

    def test_identity_change_after_route_write_does_not_claim_or_revert(self):
        write = self.run_cmd.side_effect

        def change_identity(*args):
            write(*args)
            self.data["Self"] = {"ID": "new-node"}

        self.run_cmd.side_effect = change_identity
        with self.assertRaisesRegex(RuntimeError, "inspect"):
            vpn.routes(True)
        self.run_cmd.assert_called_once()
        self.assertFalse(state.read().vpn_route)

    def test_route_verification(self):
        self.run_cmd.side_effect = None
        with self.assertRaisesRegex(RuntimeError, "verification failed"):
            vpn.routes(True)
        self.assertFalse(state.read().vpn_route)

    def test_unknown_preferences(self):
        self.prefs.clear()
        with self.assertRaisesRegex(RuntimeError, "Cannot read"):
            vpn.routes(True)
        self.run_cmd.assert_not_called()

    def wsl(self):
        self.mock("platform.release", return_value="6.18.58.1-microsoft-standard-WSL2")
        self.mock("nexus.vpn.client.FILE", self.tmp / "client" / "vpn.json")
        self.mock("nexus.vpn.client.preflight")
        self.mock(
            "nexus.core.state.read", side_effect=AssertionError("router accessed")
        )
        self.mock(
            "nexus.core.state.locked", side_effect=AssertionError("router locked")
        )
        self.prefs["advertise-routes"] = ""

    def test_wsl_without_router(self):
        self.wsl()
        self.prefs["hostname"] = "dell-wsl"
        vpn.install()
        vpn.connection("up", "dell-wsl")
        self.assertEqual(vpn.info()["mode"], "client")
        self.assertTrue(client.read()["enabled"])
        checks = [row["check"] for row in vpn.doctor()]
        self.assertIn("OpenSSH service or socket active", checks)
        self.assertNotIn("IPv4 forwarding", checks)
        self.run_cmd.assert_not_called()
        vpn.connection("down")
        self.assertFalse(client.read()["enabled"])
        vpn.uninstall(False)
        self.assertFalse(client.FILE.exists())
        self.run_cmd.assert_called_once_with("tailscale", "down")

    def test_wsl_setup_no_router_prompt(self):
        self.wsl()
        from nexus.cli.commands.vpn import setup

        self.prefs["hostname"] = "dell-wsl"
        with (
            patch("builtins.input", side_effect=AssertionError("Unexpected prompt")),
            patch("nexus.cli.commands.vpn.diagnose", return_value=0),
        ):
            self.assertEqual(setup("dell-wsl"), 0)
        self.assertFalse(vpn.info()["desired"]["subnet_router"])

    def test_wsl_rechecks_advertisements_when_resuming(self):
        self.wsl()
        self.data["BackendState"] = "Stopped"
        unsafe = self.prefs | {"advertise-routes": "192.168.77.0/24"}
        launch = self.mock("subprocess.Popen")
        launch.return_value.__enter__.return_value.communicate.return_value = ("", None)
        ts.prefs.side_effect = [self.prefs, unsafe]
        with self.assertRaisesRegex(RuntimeError, "advertised routes"):
            vpn.connection("up")
        launch.assert_not_called()
        self.assertFalse(client.read()["enabled"])

    def test_wsl_rechecks_before_changing_peer_name(self):
        self.wsl()
        ts.prefs.side_effect = [self.prefs, self.prefs | {"ssh": True}]
        with self.assertRaisesRegex(RuntimeError, "Tailscale SSH"):
            vpn.connection("up", "lab-wsl")
        self.run_cmd.assert_not_called()
        self.assertFalse(client.read()["enabled"])

    def test_no_wsl_advertisements(self):
        self.wsl()
        for flag in (True, False):
            with self.assertRaisesRegex(RuntimeError, "client"):
                vpn.routes(flag)
        self.prefs["advertise-routes"] = "10.24.0.0/16"
        with self.assertRaises(RuntimeError):
            vpn.connection("up")
        self.run_cmd.assert_not_called()

    def test_wsl_name(self):
        self.wsl()
        for name in ("--ssh", "invalid name", "x;reboot"):
            with self.assertRaises(RuntimeError):
                vpn.connection("up", name)

        def change(*args):
            self.prefs["hostname"] = args[-1].split("=")[1]

        self.run_cmd.side_effect = change
        vpn.connection("up", "dell-wsl")
        self.run_cmd.assert_called_once_with("tailscale", "set", "--hostname=dell-wsl")

    def test_private_wsl_state_still_shows_runtime(self):
        self.wsl()
        with patch.object(client, "read", side_effect=PermissionError()):
            report = vpn.info()
            self.assertIsNone(report["desired"]["enabled"])
            self.assertEqual(report["connection"], "Running")

    def test_relay_is_reachable(self):
        self.run_cmd.side_effect = None
        self.run_cmd.return_value = "pong via DERP(hel) in 98ms"
        self.assertIn("DERP", ts.ping("dell-wsl"))
        self.assertIn("--until-direct=false", self.run_cmd.call_args.args)

    def test_first_tailscale_accept_before_default_drop(self):
        forward = (
            "-P FORWARD DROP\n-A FORWARD -j ts-forward\n-A FORWARD -j nm-sh-fw-lan"
        )
        ts = """-N ts-forward
-A ts-forward -i tailscale0 -j MARK --set-xmark 0x40000/0xff0000
-A ts-forward -m mark --mark 0x40000/0xff0000 -j ACCEPT
-A ts-forward -s 100.64.0.0/10 -o tailscale0 -j DROP
-A ts-forward -o tailscale0 -j ACCEPT"""
        chain = {
            "chain": {
                "hook": "forward",
                "family": "ip",
                "table": "filter",
                "name": "FORWARD",
            }
        }
        nft = json.dumps({"nftables": [chain]})
        self.assertTrue(network.tailscale_first(forward, ts, nft))
        self.assertFalse(
            network.tailscale_first("-A FORWARD -j DROP\n" + forward, ts, nft)
        )
        self.assertFalse(
            network.tailscale_first(forward, ts.replace("ACCEPT", "DROP"), nft)
        )
        self.assertFalse(
            network.tailscale_first(
                forward, ts, json.dumps({"nftables": [chain, chain]})
            )
        )
        self.assertFalse(network.tailscale_first(forward, ts, ""))

    def test_client_keeps_explicit_imports(self):
        self.wsl()
        self.prefs["accept-routes"] = True
        vpn.connection("up")
        self.run_cmd.assert_not_called()


class ProviderStatusTests(Isolated):
    def test_provider_rejects_incompatible_nested_status(self):
        read = self.mock("nexus.vpn.tailscale.probe")
        for fields in (
            {"TailscaleIPs": "100.64.0.1"},
            {"TailscaleIPs": ["invalid"]},
            {"BackendState": ["Running"]},
            {"Self": {"PrimaryRoutes": 42}},
            {"Peer": {"lab": {"LastSeen": 123}}},
            {"Peer": {"lab": {"Active": True, "Relay": 7}}},
            {"Peer": {"lab": {"TailscaleIPs": {"ip": "100.64.0.1"}}}},
        ):
            with self.subTest(fields=fields):
                read.return_value = json.dumps(STATUS | fields)
                self.assertEqual(ts.status(), {})
        read.return_value = json.dumps(STATUS)
        self.assertEqual(ts.status(), STATUS)
        read.return_value = json.dumps(
            {
                "BackendState": "NeedsLogin",
                "Self": None,
                "Peer": None,
                "TailscaleIPs": None,
            }
        )
        self.assertEqual(ts.status()["BackendState"], "NeedsLogin")
