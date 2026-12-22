"""Interactive terminal navigation. Every action reuses the normal CLI."""

import os
import select
import shutil
import subprocess
import sys
import termios
import textwrap
import tty

from .. import __version__
from ..vpn.client import standalone
from .maintenance import overview
from .registry import GROUPS, SYSTEM

LABELS = {
    "wan": "WAN",
    "ap": "Access point",
    "lan": "LAN",
    "vpn": "VPN",
    "ip": "IP addresses",
    "dhcp": "DHCP",
    "watch": "Live monitor",
    "config": "Configuration",
    "both": "Router + VPN",
    "doctor": "Diagnostics",
    "services": "Service management",
    "routes": "Subnet routes",
    "status": "Overview",
    "dashboard": "Dashboard",
    "router": "Router",
    "system": "System",
}
MENU = {
    "": ("dashboard", "setup", "router", "vpn", "system", "doctor", "exit"),
    "setup": ("router", "vpn", "both"),
    "router": (
        "status",
        "watch",
        "wan",
        "lan",
        "ap",
        "config",
        "doctor",
        "services",
        "setup",
    ),
    "router services": ("start", "stop", "restart", "logs", "uninstall"),
    "router ap password": ("show", "reset"),
    "system": SYSTEM,
    "vpn routes": ("status", "enable", "disable"),
    **{
        ("router " + key if key != "vpn" else key): tuple(value[1])
        for key, value in GROUPS.items()
    },
}
PROMPTS = {
    "router lan gateway": ["Gateway with prefix"],
    "router config get": ["Key"],
    "router config set": ["Key", "Value"],
    "vpn ping": ["Peer name or IP"],
    "router wan priority": ["WAN name", "Priority"],
    **{
        "router wan " + op: ["WAN name"]
        for op in ("switch", "enable", "disable", "remove", "edit")
    },
}


def options(path):
    items = list(MENU[path])
    if standalone():
        items = [x for x in items if x not in ("router", "both")]
        if path == "vpn routes":
            items = ["status"]
    if path:
        items.append("back")
    return items


def commands(path):
    if path == "setup both":
        return [["router", "setup"], ["vpn", "setup"]]
    if path.startswith("setup "):
        path = path.split()[1] + " setup"
    path = {
        "dashboard": "system status",
        "doctor": "system doctor",
        "vpn routes status": "vpn routes",
    }.get(path, path).replace("router services ", "router ")
    args = path.split()
    for label in PROMPTS.get(path, []):
        value = input(label + " (blank cancels): ").strip()
        if not value:
            return []
        if value.startswith("-"):
            raise RuntimeError("Unexpected option.")
        args.append(value)
    if path == "vpn setup":
        name = (
            input("Peer hostname (blank keeps current): ").strip()
            if standalone()
            else ""
        )
        if name:
            args.extend(["--hostname", name])
    return [args]


def key():
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd, termios.TCSANOW)
        char = os.read(fd, 1)
        if char == b"\x1b":
            if (
                select.select([fd], [], [], 0.12)[0]
                and os.read(fd, 1) in (b"[", b"O")
                and select.select([fd], [], [], 0.12)[0]
            ):
                return {b"A": "up", b"B": "down"}.get(os.read(fd, 1), "")
            return "back"
        return {
            b"": "quit",
            b"q": "quit",
            b"Q": "quit",
            b"k": "up",
            b"j": "down",
            b"\r": "enter",
            b"\n": "enter",
            b"\x04": "quit",
        }.get(char, "")
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)


def label(item):
    return LABELS.get(item, item.capitalize())


def choose(path, items, summary, index):
    color = "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"
    while True:
        print(
            "\033[H\033[2J"
            + f"  NEXUS    {__version__}    "
            + " / ".join(map(label, path.split()))
        )
        print("  " + "─" * 48)
        print(
            textwrap.fill(
                summary,
                width=max(24, shutil.get_terminal_size().columns - 2),
                initial_indent="  ",
                subsequent_indent="  ",
            )
            + "\n"
        )
        for i, item in enumerate(items):
            line = ("  ▸ " if i == index else "    ") + label(item)
            print("\033[1;36m" + line + "\033[0m" if color and i == index else line)
        print("\n  ↑↓ Move   Enter Select   Esc Back   Q Quit", flush=True)
        hit = key()
        if hit in ("back", "quit"):
            return hit
        if hit == "enter":
            return items[index]
        index = (index + {"down": 1, "up": -1}.get(hit, 0)) % len(items)


def header():
    try:
        info = overview()
        parts = [info["device"], info["platform"]]
        if "router" in info:
            parts.extend(
                [
                    "Router " + info["router"],
                    "WAN " + (info["wan"] or "—"),
                    "Internet " + info["internet"],
                ]
            )
        parts.extend(
            [
                "VPN " + info["vpn"],
                info["ipv4"] or "—",
                "Peers "
                + str(
                    info["online_peers"] if info["online_peers"] is not None else "—"
                ),
            ]
        )
        return "  ·  ".join("".join(c for c in v if c.isprintable()) for v in parts)
    except (RuntimeError, OSError, ValueError):
        return "Status unavailable. Try Diagnostics."


def invoke(args):
    # Keep the menu unprivileged across commands that re-exec via sudo.
    executable = sys.argv[0]
    cmd = (
        [sys.executable, "-I", executable]
        if os.path.isfile(executable) and not executable.endswith(".py")
        else [sys.executable, "-m", "nexus"]
    )
    return subprocess.call([*cmd, *args])


def wizard(start=""):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise RuntimeError("Interactive terminal required. Use --help for commands.")
    if start.startswith("router") and standalone():
        raise RuntimeError("Use nexus vpn setup on WSL.")
    stack = [start]
    selected: dict[str, int] = {}
    summary = header()
    while stack:
        path = stack[-1]
        items = options(path)
        action = choose(path, items, summary, selected.get(path, 0))
        if action in ("quit", "exit"):
            return 0
        if action == "back":
            stack.pop()
            continue
        selected[path] = items.index(action)
        target = (path + " " + action).strip()
        if target in MENU:
            stack.append(target)
            continue
        print("\033[H\033[2J", end="", flush=True)
        try:
            for args in commands(target):
                print("  nexus " + " ".join(args[:2]), flush=True)
                if invoke(args):
                    break
                if args in (
                    ["system", "uninstall"],
                    ["system", "update"],
                    ["system", "restore"],
                ):
                    return 0
        except (OSError, RuntimeError) as exc:
            print(exc)
        except KeyboardInterrupt:
            print("Cancelled.")
        input("\nEnter to return ")
        summary = header()
    return 0
