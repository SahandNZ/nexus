"""Opt-in Linux routing check. Only runs in a new, empty network namespace."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from nexus.core.config import AccessPoint, Config, Link
from nexus.network import routing
from nexus.system import routes, run


def run_isolated():
    # Always create our own namespace. Never accept a caller-supplied namespace ID.
    parent = os.readlink("/proc/self/ns/net")
    command = [
        "unshare",
        "--user",
        "--map-root-user",
        "--net",
        "--",
        sys.executable,
        "-c",
        "from isolated_routes import exercise; exercise(" + repr(parent) + ")",
    ]
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(
            (
                str(Path(__file__).parent),
                str(Path(__file__).resolve().parents[2] / "src"),
            )
        ),
    }
    return subprocess.call(command, env=env)


def exercise(parent):
    if os.readlink("/proc/self/ns/net") == parent or os.readlink(
        "/proc/self/ns/net"
    ) == os.readlink("/proc/1/ns/net"):
        raise RuntimeError("No network isolation")
    if [r["ifname"] for r in json.loads(run("ip", "-j", "link"))] != ["lo"]:
        raise RuntimeError("Expected an empty test network")
    for dev, prefix, metric in (
        ("lab0", "192.0.2", "600"),
        ("lab1", "198.51.100", "20900"),
    ):
        run("ip", "link", "add", dev, "type", "dummy")
        run("ip", "addr", "add", prefix + ".2/24", "dev", dev)
        run("ip", "link", "set", dev, "up")
        run(
            "ip",
            "route",
            "add",
            "default",
            "via",
            prefix + ".1",
            "dev",
            dev,
            "metric",
            metric,
        )
    home = Link("home", "lab0", "Lab", owned=False)
    phone = Link("mobile", "lab1", "Lab2")
    c = Config(AccessPoint("ap", "LabAP"), {"home": home, "mobile": phone})
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.object(routing, "MARKER", Path(tmp) / "route.json"),
        patch.object(
            routing, "active", side_effect={"lab0": "home", "lab1": "mobile"}.get
        ),
    ):
        assert routing.selected(c) == "home"
        routing.apply(c, phone)
        assert routing.selected(c) == "mobile"
        try:
            with routing.transaction():
                routing.apply(c, home)
                assert routing.selected(c) == "home"
                raise RuntimeError("simulated failure")
        except RuntimeError as exc:
            if str(exc) != "simulated failure":
                raise
        assert routing.selected(c) == "mobile"
        routing.apply(c, None, block=True)
        assert routing.selected(c) is None
        routing.set_route(None)
        assert routing.selected(c) == "home" and len(routes()) == 2
    print(
        "IPv4 preference, strict fallback and rollback passed in an isolated namespace."
    )


if __name__ == "__main__":
    raise SystemExit(run_isolated())
