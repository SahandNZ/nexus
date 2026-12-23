"""Argument parsing, elevation and exit codes."""

import argparse
import fcntl
import logging
import os
import subprocess
import sys
from pathlib import Path

from .. import __version__, router
from ..network.access import local_access
from ..services.status import snapshot, stale
from ..system import BIN
from .registry import register


def parser():
    p = argparse.ArgumentParser(
        prog="nexus",
        description="Run nexus without arguments for the interactive menu.",
        allow_abbrev=False,
    )
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--verbose", "-v", action="store_true", help="diagnostics on stderr")
    register(p)
    return p


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        if argv in (["_run"], ["_cleanup"]):
            if os.geteuid():
                raise RuntimeError("Internal service commands require root.")
            os.umask(0o077)
            logging.basicConfig(level=logging.INFO)
            (router.monitor if argv == ["_run"] else router.stop)()
            return 0
        if not argv:
            if not sys.stdin.isatty() or not sys.stdout.isatty():
                parser().print_help()
                return 0
            from .wizard import wizard

            return wizard()
        args = parser().parse_args(argv)
        if args.json and not args.supports_json:
            raise RuntimeError("--json is unavailable for this command.")
        if args.verbose:
            logging.basicConfig(level=logging.DEBUG)
        if (
            args.action == "vpn"
            and args.operation in ("down", "logout", "uninstall")
            and os.environ.get("SSH_CONNECTION")
            and not args.dry_run
        ):
            print("Warning: this SSH session may disconnect.", file=sys.stderr)
        if args.action == "install" or (
            args.action == "router" and args.section == "setup"
        ):
            from ..vpn.client import standalone

            if standalone():
                raise RuntimeError("Use nexus vpn setup on WSL.")
        if args.risk and not args.dry_run:
            report = snapshot()
            ap = report.get("ap", {})
            safe_ap = (
                ap.get("interface")
                if ap.get("connected") is True
                and report.get("timestamp")
                and not stale(report)
                else None
            )
            local_access(args.risk, safe_ap)
        if args.privileged and not (
            args.dry_run
            and (
                args.action in ("install", "vpn")
                or (args.action == "router" and args.section == "setup")
            )
        ):
            if os.geteuid():
                if Path(sys.argv[0]).resolve() != BIN:
                    raise RuntimeError(
                        "Run sudo python3 -I bootstrap.py --install first."
                    )
                os.execv("/usr/bin/sudo", ["sudo", "--", str(BIN), *argv])
            os.umask(0o077)
        logging.debug("Running %s %s", args.action, getattr(args, "operation", ""))
        if args.privileged and not args.dry_run and Path(sys.argv[0]).resolve() == BIN:
            # Serialize interactive changes including systemd stop/uninstall. The
            # daemon takes only the state lock, so ExecStopPost cannot deadlock.
            with BIN.open("rb") as handle:
                fcntl.flock(handle, fcntl.LOCK_EX)
                return args.handler(args) or 0
        return args.handler(args) or 0
    except (
        OSError,
        RuntimeError,
        ValueError,
        EOFError,
        subprocess.TimeoutExpired,
    ) as exc:
        print("nexus:", str(exc) or "input required", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
