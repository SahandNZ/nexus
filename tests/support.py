"""Synthetic devices, an isolated state directory and no access to host commands."""

import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from nexus.core import state
from nexus.core.config import AccessPoint, Config, Link, State
from nexus.network import profiles


def uid(n):
    return str(uuid.UUID(int=n))


def fixture():
    return State(
        Config(
            AccessPoint(uid(3), "LabAP"),
            {
                "home": Link(uid(1), "wlan0", "Lab", owned=False),
                "mobile": Link(uid(2), "nxwan0", "Phone", 200, metered=True),
            },
        ),
        "Lab",
        "Nexus-Primary",
        {},
    )


class Isolated(unittest.TestCase):
    def mock(self, *args, **kwargs):
        ctx = patch(*args, **kwargs)
        obj = ctx.start()
        self.addCleanup(ctx.stop)
        return obj

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        # The CLI compares the resolved executable against its installation path.
        self.tmp = Path(d.name).resolve()
        self.st = fixture()
        self.c = self.st.config
        self.mock(
            "subprocess.run", side_effect=AssertionError("Unexpected host command")
        )
        self.mock("nexus.core.state.STATE", self.tmp / "state.json")
        self.mock("nexus.network.routing.MARKER", self.tmp / "route.json")
        self.mock("nexus.network.profiles.KEYS", self.tmp)
        self.mock("nexus.network.interfaces.HEALTH", self.tmp / "health.json")
        self.mock("nexus.services.status.HEALTH", self.tmp / "health.json")
        self.mock("os.umask")
        self.mock("os.geteuid", return_value=os.getuid())
        self.mock("nexus.services.switching.running", return_value=True)
        state.save(self.st)

    def key(self, u):
        profiles.path(u.uuid).write_text(profiles.text_for(u, "Lab", "test-only"))
        profiles.path(u.uuid).chmod(0o600)


class Routes(Isolated):
    def setUp(self):
        super().setUp()
        self.rr = [
            dict(dev="wlan0", gateway="192.0.2.1", metric=600),
            dict(dev="nxwan0", gateway="198.51.100.1", metric=20900),
        ]
        self.devices = {u.interface: u.uuid for u in self.c.uplinks.values()}
        self.mock("nexus.network.routing.routes", side_effect=lambda: self.rr.copy())
        self.mock("nexus.network.routing.lookup", side_effect=self.lookup)
        self.mock("nexus.network.routing.addresses", return_value=["192.0.2.3"])
        self.cmd = self.mock("nexus.network.routing.run", side_effect=self.command)
        for mod in (
            "network.routing",
            "services.switching",
            "network.health",
            "services.uplinks",
            "network.interfaces",
            "router",
        ):
            self.mock(
                f"nexus.{mod}.active", side_effect=lambda dev: self.devices.get(dev, "")
            )
        self.mock("nexus.services.switching.connection_radio", return_value=("bg", 6))
        self.pings = self.mock(
            "nexus.services.switching.measure", return_value={"mobile": ([20, None], 2)}
        )

    def lookup(self, target):
        return min(self.rr, key=lambda r: r["metric"]) if self.rr else {}

    def command(self, *args):
        self.assertEqual(args[:3], ("ip", "-4", "route"))
        self.assertEqual(args[-4:], ("metric", "77", "proto", "177"))
        row = {"metric": 77, "protocol": "177"}
        if "unreachable" in args:
            row["type"] = "unreachable"
        else:
            row.update(dev=args[8], gateway=args[6])
        if args[3] == "add":
            self.rr.append(row)
        else:
            self.rr.remove(row)
        return ""
