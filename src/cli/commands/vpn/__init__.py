"""VPN command tree."""

from ....vpn import client, service
from ...output import emit

HELP = {
    "config": "show desired and runtime VPN configuration",
    "status": "show the optional VPN",
    "install": "install the signed provider package",
    "setup": "configure VPN interactively",
    "up": "connect or authenticate",
    "down": "disconnect and keep the identity",
    "peers": "list visible peers",
    "ip": "print overlay addresses",
    "ping": "test a peer path",
    "routes": "inspect or manage LAN advertisement",
    "doctor": "diagnose connectivity",
    "logs": "read redacted daemon logs",
    "logout": "forget this login",
    "uninstall": "remove managed software",
}


def register(subs):
    from ...registry import command

    group = command(
        subs, "vpn", "manage private remote access", execute, json_output=True
    )
    nested = group.add_subparsers(dest="operation")
    for name, desc in HELP.items():
        change = name in ("install", "setup", "up", "down", "logout", "uninstall")
        p = command(
            nested,
            name,
            desc,
            execute,
            change=change,
            json_output=name in ("config", "status", "peers", "doctor", "routes", "ip"),
        )
        if name in ("setup", "up"):
            p.add_argument(
                "--hostname",
                help="set the WSL peer name without changing the Linux hostname",
            )
        if name == "down":
            p.add_argument("--yes", action="store_true")
        if name == "routes":
            actions = p.add_subparsers(dest="route_action")
            for action in ("enable", "disable"):
                command(
                    actions, action, action + " LAN advertisement", execute, change=True
                )
        if name == "uninstall":
            p.add_argument("--purge", action="store_true")
        if name == "logs":
            p.add_argument("-f", "--follow", action="store_true")
            p.add_argument("--lines", type=int, default=50)
        if name == "ping":
            p.add_argument("peer")
        if name in ("peers", "ip"):
            selection = p.add_mutually_exclusive_group()
            for option in ("4", "6") if name == "ip" else ("online", "offline"):
                selection.add_argument(
                    "--" + option, dest="filter", action="store_const", const=option
                )


def confirm(word, message):
    if input(f"{message} Type {word} to proceed: ") != word:
        raise RuntimeError("Cancelled.")


def summary():
    report = service.info()
    print("Nexus VPN")
    emit(report, False, 2)


def validate_hostname(hostname):
    if hostname is not None:
        if not client.standalone():
            raise RuntimeError("--hostname is only for a WSL client.")
        client.validate_name(hostname)


def setup(hostname=None):
    validate_hostname(hostname)
    if client.standalone():
        client.preflight()
        print("WSL client mode. No AP, forwarding or subnet advertisement.")
    p = service.provider()
    if not p.installed():
        confirm("INSTALL", "Install the VPN provider?")
        service.install()
    service.connection("up", hostname)
    r = service.info()
    if r["lan"] and input(
        f"Advertise {r['lan']} to authorized peers? [y/N] "
    ).lower() in ("y", "yes"):
        service.routes(True)
    elif not r["lan"] and not client.standalone():
        print("LAN unavailable. Check nexus router lan status.")
    print("Checking connectivity. Test a specific peer with nexus vpn ping NAME.")
    code = diagnose(False)
    summary()
    return code


def diagnose(as_json):
    checks = service.doctor()
    if as_json:
        emit(checks, True)
    else:
        for row in checks:
            print("[{level}] {check} {hint}".format(**row).rstrip())
    return int(any(row["level"] == "FAIL" for row in checks))


def execute(args):
    if not args.operation and not args.json:
        import sys

        if sys.stdin.isatty() and sys.stdout.isatty():
            from ...wizard import wizard

            return wizard("vpn")
    op = args.operation or "status"
    p = service.provider()
    if args.dry_run:
        validate_hostname(getattr(args, "hostname", None))
        if op == "routes" and client.standalone():
            raise RuntimeError(
                "WSL is a client. Run route management on the Nexus router."
            )
        print(
            "Would",
            op,
            getattr(args, "route_action", ""),
            p.NAME,
            "and erase saved identity" if getattr(args, "purge", False) else "",
        )
        return
    if op == "config":
        data = service.info()
        emit(
            {
                k: data[k]
                for k in (
                    "mode",
                    "provider",
                    "desired",
                    "accept_dns",
                    "accept_routes",
                    "advertised_routes",
                    "exit_node",
                )
            },
            args.json,
        )
    elif op == "status":
        if args.json:
            emit(service.info(), True)
        else:
            summary()
    elif op == "doctor":
        return diagnose(args.json)
    elif op == "routes":
        if args.route_action:
            service.routes(args.route_action == "enable")
        else:
            emit(service.route_report(), args.json)
    elif op == "peers" or op == "ip":
        data = p.status()
        if not data:
            raise RuntimeError("No VPN status. Check nexus vpn doctor.")
        if op == "ip":
            ips = {
                k: v
                for k, v in p.addresses(data).items()
                if not args.filter or k == "ipv" + args.filter
            }
            if args.json:
                emit(ips, True)
            elif ips:
                print(*ips.values(), sep="\n")
            return int(not ips)
        peers = [
            row
            for row in p.peers(data)
            if not args.filter or row["online"] is (args.filter == "online")
        ]
        if args.json:
            emit(peers, True)
        else:
            fmt = "{:22} {:18} {:10} {:9} {:15} {:8} {}"
            print(fmt.format("Device", "IP", "OS", "Online", "Path", "ms", "Last seen"))
            for row in peers:
                print(
                    fmt.format(
                        *(str(v) if v is not None else "—" for v in row.values())
                    )
                )
    elif op == "logs":
        p.logs(args.lines, args.follow)
    elif op == "ping":
        print(p.ping(args.peer))
    elif op == "setup":
        return setup(args.hostname)
    elif op == "install":
        service.install()
    elif op == "uninstall":
        confirm("REMOVE", "Remote access may be lost. Remove Nexus-managed VPN?")
        if args.purge:
            confirm("PURGE", "Permanently erase local VPN identities and settings?")
        service.uninstall(args.purge)
    else:
        if op == "logout":
            confirm(
                "LOGOUT", "Remote access will be lost and login will be required again."
            )
        if op == "down" and not args.yes:
            confirm("DOWN", "Disconnecting may end VPN and SSH sessions.")
        service.connection(op, getattr(args, "hostname", None))
    if args.privileged:
        print("Completed", op)
