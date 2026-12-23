"""Nexus LAN observations use synthetic neighbors and an isolated lease file."""

import json

from support import Isolated

from nexus.core import state
from nexus.network import lan, profiles
from nexus.services import settings


class LanTests(Isolated):
    def setUp(self):
        super().setUp()
        self.c.ap.interface = "labap1"
        self.c.ap.gateway = "10.79.0.1/24"
        state.save(self.st)
        self.active = self.mock("nexus.network.lan.active", return_value=self.c.ap.uuid)
        self.addresses = self.mock(
            "nexus.network.lan.addresses", return_value=[self.c.ap.gateway]
        )
        self.run = self.mock("nexus.network.lan.run", return_value="shared")
        self.mock("nexus.network.lan.LEASE_DIR", self.tmp)
        self.leases = self.tmp / "dnsmasq-labap1.leases"

    def test_status_scoped_to_saved_uuid(self):
        report = lan.status(self.c)
        self.run.assert_called_once_with(
            "nmcli", "-g", "ipv4.method", "con", "show", "uuid", self.c.ap.uuid
        )
        self.assertEqual(report["subnet"], "10.79.0.0/24")
        self.assertEqual(report["ipv4"], ["10.79.0.1"])
        for key in (
            "profile_active",
            "gateway_assigned",
            "dhcp_configured",
            "dns_forwarding_configured",
        ):
            self.assertTrue(report[key])

    def test_dhcp_ignores_other_prefix(self):
        self.addresses.return_value = ["10.79.0.1/16"]
        self.leases.write_text("0 02:00:00:00:00:01 10.79.0.3 old *")
        info = lan.dhcp(self.c)
        self.assertFalse(info["gateway_assigned"])
        self.assertFalse(info["leases_available"])

    def test_unrelated_active_connection(self):
        self.active.return_value = self.c.primary.uuid
        self.leases.write_text("0 02:00:00:00:00:01 10.79.0.3 old *")
        self.assertEqual(lan.clients(self.c), [])
        self.run.assert_not_called()
        report = lan.dhcp(self.c)
        self.assertFalse(report["profile_active"])
        self.assertFalse(report["gateway_assigned"])
        self.assertTrue(report["dhcp_configured"])
        self.assertFalse(report["leases_available"])
        self.assertEqual(report["leases"], [])
        self.addresses.assert_not_called()

    def test_neighbor_interface_subnet_and_states(self):
        base = {
            "dst": "10.79.0.7",
            "lladdr": "02:00:00:00:00:0A",
            "state": ["REACHABLE"],
        }
        self.run.return_value = json.dumps(
            [
                base,
                base | {"dst": "10.79.0.8", "state": "STALE"},
                base | {"dev": "eth1"},
                base | {"dst": "10.79.1.7"},
                base | {"dst": "10.79.0.1"},
                base | {"dst": "10.79.0.255"},
                base | {"state": ["FAILED"]},
                base | {"state": ["INCOMPLETE"]},
                {"dst": "10.79.0.9"},
                base | {"dst": "invalid"},
            ]
        )
        self.assertEqual(
            lan.clients(self.c),
            [
                {
                    "ipv4": "10.79.0.7",
                    "mac": "02:00:00:00:00:0a",
                    "state": ["REACHABLE"],
                },
                {"ipv4": "10.79.0.8", "mac": "02:00:00:00:00:0a", "state": ["STALE"]},
            ],
        )
        self.run.assert_called_once_with(
            "ip", "-j", "-4", "neigh", "show", "dev", "labap1"
        )

    def test_lease_expiration_and_subnet(self):
        self.mock("nexus.network.lan.time.time", return_value=1000)
        self.leases.write_text("""1100 02:00:00:00:00:01 10.79.0.8 laptop client-id
0 02:00:00:00:00:02 10.79.0.9 * *
999 02:00:00:00:00:03 10.79.0.10 expired *
1000 02:00:00:00:00:04 10.79.0.11 just-expired *
2000 02:00:00:00:00:05 10.80.0.8 other-lan *
2000 02:00:00:00:00:06 10.79.0.1 gateway *
2000 invalid 10.79.0.3 bad-mac *
broken
""")
        report = lan.dhcp(self.c)
        self.assertTrue(report["leases_available"])
        self.assertEqual(
            report["leases"],
            [
                {
                    "ipv4": "10.79.0.8",
                    "mac": "02:00:00:00:00:01",
                    "hostname": "laptop",
                    "expires_at": 1100,
                },
                {
                    "ipv4": "10.79.0.9",
                    "mac": "02:00:00:00:00:02",
                    "hostname": None,
                    "expires_at": None,
                },
            ],
        )
        self.assertNotIn("client-id", json.dumps(report))

    def test_unavailable_and_empty_lease_file(self):
        self.assertFalse(lan.dhcp(self.c)["leases_available"])
        self.leases.touch()
        report = lan.dhcp(self.c)
        self.assertTrue(report["leases_available"])
        self.assertEqual(report["leases"], [])
        self.run.return_value = "manual"
        self.assertFalse(lan.dhcp(self.c)["leases_available"])
        self.run.return_value = "shared"
        self.addresses.return_value = []
        self.assertFalse(lan.dhcp(self.c)["leases_available"])

    def test_refuses_lease_symlink(self):
        self.leases.symlink_to(state.STATE)
        with self.assertRaises(OSError):
            lan.dhcp(self.c)

    def test_gateway_validated_without_writing(self):
        routes = self.mock("nexus.network.routing.run", return_value="[]")
        settings.update("ap.gateway", "10.60.0.1/24", dry_run=True)
        self.assertEqual(state.read(), self.st)
        routes.return_value = '[{"dst":"10.60.0.0/16","dev":"docker0"}]'
        with self.assertRaisesRegex(RuntimeError, "overlaps"):
            settings.update("ap.gateway", "10.60.0.1/24")
        self.assertEqual(state.read(), self.st)

    def test_change_gateway_keeps_key_and_restarts(self):
        self.key(self.c.ap)
        f = profiles.path(self.c.ap.uuid)
        original_psk = f.read_text().split("psk=")[1].splitlines()[0]
        self.mock("nexus.services.settings.check_subnet")
        self.mock("nexus.network.profiles.run", return_value=self.c.ap.uuid)
        self.mock("nexus.services.settings.active", return_value=self.c.ap.uuid)
        self.mock("nexus.services.settings.running", return_value=True)
        reconcile = self.mock("nexus.services.settings.reconcile_ap")
        settings.update("ap.gateway", "10.60.0.1/24")
        saved = state.read().config
        self.assertEqual(saved.ap.gateway, "10.60.0.1/24")
        self.assertIn("address1=10.60.0.1/24", f.read_text())
        self.assertIn("psk=" + original_psk, f.read_text())
        reconcile.assert_called_once_with(saved, restart=True)
