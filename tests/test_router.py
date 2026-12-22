import io
import json
import unittest
from unittest.mock import patch

from support import fixture, uid

from nexus import cli, system
from nexus.installation import installer as install
from nexus.network import access, interfaces, profiles, routing, wireless
from nexus.policy import score
from nexus.services import status
from nexus.services.failover import choose
from nexus.system import MOBILE


def prefer_mobile(primary, mobile, enabled):
    result, _ = choose(
        fixture().config,
        {"home": primary, "mobile": mobile},
        "mobile" if enabled else "home",
    )
    return result == "mobile"


FAST = [[12, 18]] * 7
SLOW = [[50, 65]] * 7
DEAD = [[None, None]] * 2


class PolicyTests(unittest.TestCase):
    def test_primary(self):
        self.assertFalse(prefer_mobile(FAST, SLOW, False))

    def test_failover(self):
        self.assertTrue(prefer_mobile(DEAD, FAST, False))
        self.assertFalse(prefer_mobile(FAST, DEAD, True))
        self.assertFalse(prefer_mobile(DEAD, DEAD, True))

    def test_window(self):
        self.assertFalse(prefer_mobile(SLOW[:6], FAST[:6], False))
        self.assertTrue(prefer_mobile(SLOW, FAST, False))

    def test_hysteresis(self):
        other = [[13, 15]] * 7
        self.assertTrue(prefer_mobile(FAST, other, True))
        self.assertFalse(prefer_mobile(FAST, other, False))
        self.assertFalse(prefer_mobile(FAST, FAST, True))

    def test_loss(self):
        self.assertGreater(score([[1, None]]), score(SLOW))


class NetworkTests(unittest.TestCase):
    def test_p2p(self):
        info = """phy#0
 Interface wlan0
 Interface nxwan0
 Interface nxap0
 Unnamed/non-netdev interface
    wdev 0x15
    addr 02:00:00:00:00:01
    type P2P-device
"""
        self.assertEqual(wireless.idle_p2p(info, "wlan0"), "0x15")
        self.assertIsNone(wireless.idle_p2p(info + " type P2P-GO", "wlan0"))
        self.assertIsNone(wireless.idle_p2p(info, "other"))
        self.assertIsNone(wireless.idle_p2p(info + info, "wlan0"))

    def test_channels(self):
        for text, expected in [
            ("6 (2437 MHz)", ("bg", 6)),
            ("48 (5240 MHz)", ("a", 48)),
            ("116 (5580 MHz)", None),
            ("1 (5955 MHz)", None),
        ]:
            with patch.object(system, "maybe", return_value="channel " + text):
                self.assertEqual(system.channel("wlan0"), expected)

    def test_ssid_input(self):
        for name in ("", "a\nb", "a;b", "a" * 33, " test"):
            with self.assertRaises(RuntimeError):
                install.ssid(name)

    def test_profile(self):
        secret = "fixture-only"
        profile = profiles.text_for(fixture().config.ap, "Nexus-AP", secret)
        self.assertIn("psk=" + secret, profile)
        self.assertNotIn(
            secret,
            profiles.text_for(fixture().config.uplinks["mobile"], "Mobile", secret),
        )
        for item in (
            "group=ccmp;",
            "pairwise=ccmp;",
            "method=shared",
            "never-default=true",
        ):
            self.assertIn(item, profile)
        self.assertIn(
            "route-metric=900",
            profiles.text_for(fixture().config.uplinks["mobile"], "Mobile", secret),
        )

    def test_channel_gate(self):
        c = fixture().config
        with (
            patch.object(interfaces, "check_radio"),
            patch.object(
                interfaces,
                "active",
                side_effect=lambda d: uid(1) if d == "wlan0" else "",
            ),
            patch.object(interfaces, "channel", return_value=("bg", 6)),
        ):
            for ch in (6, 11):
                with patch.object(
                    interfaces, "available", return_value=[(("bg", ch), 90)]
                ):
                    if ch == 6:
                        self.assertEqual(
                            interfaces.connection_radio(c, c.uplinks["mobile"], {}),
                            ("bg", 6),
                        )
                    else:
                        with self.assertRaisesRegex(RuntimeError, "Channel"):
                            interfaces.connection_radio(c, c.uplinks["mobile"], {})

    def test_vpn(self):
        rr = [dict(dev=MOBILE, gateway="192.0.2.1"), dict(dev="tun0")]
        with (
            patch.object(routing, "active", return_value=uid(2)),
            patch.object(routing, "owned", return_value=None),
        ):
            self.assertFalse(routing.allowed(fixture().config, rr))

    def test_ssh_guard(self):
        with (
            patch.dict("os.environ", SSH_CONNECTION="192.0.2.9 11 192.0.2.1 22"),
            patch.object(
                access,
                "maybe",
                side_effect=lambda *a: json.dumps([{"dev": "wl7"}])
                if "route" in a
                else json.dumps(
                    [dict(ifname="wl7", addr_info=[dict(local="192.0.2.1")])]
                ),
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "wl7"):
                access.local_access()
            access.local_access("route", "wl7")

    def test_unknown_ssh(self):
        with (
            patch.dict("os.environ", SSH_CONNECTION="192.0.2.3 1234 192.0.2.1 22"),
            patch.object(access, "maybe", return_value="[]"),
        ):
            with self.assertRaisesRegex(RuntimeError, "SSH"):
                access.local_access()

    def test_cli(self):
        self.assertEqual(cli.parser().parse_args(["install"]).ssid, "Nexus")
        self.assertTrue(cli.parser().parse_args(["status", "--json"]).json)

    def test_status(self):
        with (
            patch.object(status, "maybe", return_value=""),
            patch.object(status.shutil, "which", return_value=True),
            patch("sys.stdout", new_callable=io.StringIO) as out,
        ):
            cli.main(["status", "--json"])
            self.assertIn("links", json.loads(out.getvalue()))
