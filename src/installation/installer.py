"""Local provisioning and reversible migration from the two legacy services."""

import ipaddress
import json
import shutil
import sys
import time
import uuid
from pathlib import Path

from ..core import state
from ..core.config import State, gateway, interface, require, ssid
from ..network import profiles
from ..network.interfaces import index
from ..network.wireless import capability, scan
from ..system import (
    AP,
    BIN,
    DIR,
    MOBILE,
    SAFE_PATH,
    STATE,
    UNIT,
    active,
    channel,
    maybe,
    routes,
    run,
    trusted,
    write,
)
from .migration import legacy_state, pause, start_command, verify_legacy

TOOLS = ("nmcli", "iw", "ip", "ping", "systemctl", "dnsmasq", "journalctl")

SERVICE = """[Unit]
Description=Nexus private Wi-Fi and uplink selection
After=NetworkManager.service
Wants=NetworkManager.service

[Service]
Type=simple
RuntimeDirectory=nexus-router
ExecStart=/usr/local/bin/nexus _run
ExecStopPost=/usr/local/bin/nexus _cleanup
Restart=on-failure
RestartSec=15
UMask=0077
Environment=PYTHONUNBUFFERED=1
TimeoutStopSec=50

[Install]
WantedBy=multi-user.target
"""


def primary_device(requested):
    devices = maybe("nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "dev").splitlines()
    found = [
        d.split(":")[0]
        for d in devices
        if d.endswith(":wifi:connected") and d.split(":")[0] not in (AP, MOBILE)
    ]
    if requested is not None:
        require(requested in found, "Primary must be a connected Wi-Fi interface.")
        return requested
    require(len(found) == 1, "Specify one connected Wi-Fi interface using --primary.")
    return found[0]


def choose_gateway(requested, rows, legacy_ap=False):
    networks = []
    for row in rows:
        if row.get("dst", "default") == "default":
            continue
        network = ipaddress.ip_network(row["dst"], strict=False)
        if legacy_ap and row.get("dev") == AP:
            if not requested and row.get("prefsrc"):
                requested = f"{row['prefsrc']}/{network.prefixlen}"
            continue
        networks.append(network)
    choices = (
        [requested]
        if requested is not None
        else (f"10.42.{i}.1/24" for i in range(256))
    )
    for value in choices:
        address = gateway(value)
        if not any(address.network.overlaps(other) for other in networks):
            return str(address)
    raise RuntimeError(
        "Private subnet overlaps an existing route. Specify an unused --gateway ADDRESS/PREFIX."
    )


def plan(args):
    missing = [t for t in TOOLS if not shutil.which(t, path=SAFE_PATH)]
    require(not missing, "Missing tools: " + ", ".join(missing))
    require(not maybe("systemctl", "cat", UNIT.name), "Existing systemd unit detected.")
    require(
        not any(p.exists() for p in (DIR, UNIT)),
        "Existing install. Use nexus router status.",
    )
    sta = interface(primary_device(args.primary))
    ap = interface(args.ap_interface)
    second = interface(args.secondary)
    require(len({sta, ap, second}) == 3, "Use separate interface names.")
    require(
        capability(sta, 1, 1) is not False, "This radio does not support AP + station."
    )
    radio = channel(sta)
    require(radio, "Connect to channel 1–13 or 36/40/44/48 first.")
    uid = str(uuid.UUID(active(sta)))
    require(
        run("nmcli", "-g", "connection.autoconnect", "con", "show", "uuid", uid)
        == "yes",
        "Enable autoconnect on the primary Wi-Fi profile before installing.",
    )
    name = run("nmcli", "-e", "no", "-g", "connection.id", "con", "show", "uuid", uid)
    legacy = legacy_state()
    temporary = None
    if (
        second == MOBILE
        and index(MOBILE).exists()
        and "nexus-wan.service" not in legacy
    ):
        candidate = maybe(
            "nmcli", "-g", "connection.uuid", "con", "show", "Nexus-Mobile-Test"
        )
        if candidate and candidate == active(MOBILE):
            require(args.migrate, "Use --migrate for the temporary mobile test.")
            require(
                maybe(
                    "nmcli",
                    "-g",
                    "connection.interface-name",
                    "con",
                    "show",
                    "uuid",
                    candidate,
                )
                == MOBILE,
                "Unexpected mobile interface",
            )
            timers = run(
                "systemctl",
                "list-units",
                "--type=timer",
                "--state=active",
                "--no-legend",
                "--plain",
            )
            for line in timers.splitlines():
                timer = line.split()[0]
                if timer.startswith("run-") and timer.endswith(".timer"):
                    body = maybe(
                        "systemctl",
                        "show",
                        "-p",
                        "ExecStart",
                        "--value",
                        timer[:-6] + ".service",
                    )
                    require(
                        "nxwan0" not in body,
                        "Wait until the temporary mobile cleanup timer expires.",
                    )
            temporary = str(uuid.UUID(candidate))
    for dev in (ap, second):
        if dev == MOBILE and temporary:
            continue
        if Path("/sys/class/net", dev).exists():
            expected = "nexus-wan.service" if dev == MOBILE else "nexus-wifi.service"
            require(
                dev in (AP, MOBILE) and legacy.get(expected, {}).get("running"),
                f"{dev} in use. End temporary test first.",
            )
    address = choose_gateway(
        args.gateway,
        json.loads(run("ip", "-j", "-4", "route", "show", "table", "main")),
        "nexus-wifi.service" in legacy,
    )
    require(
        not any(r.get("metric") == 77 for r in routes())
        or "nexus-wan.service" in legacy,
        "Reserved route metric 77 / protocol 177 in use.",
    )
    names = maybe("nmcli", "-g", "NAME", "con", "show").splitlines()
    label = ssid(args.primary_name)
    require(name == label or label not in names, "Primary label already exists")
    require(
        label
        not in ("Nexus-Mobile", "Nexus-AP", "Nexus-Mobile-Router", "Nexus-AP-Router"),
        "Reserved label",
    )
    home = maybe(
        "nmcli", "-e", "no", "-g", "802-11-wireless.ssid", "con", "show", "uuid", uid
    )
    return {
        "home_ssid": home,
        "gateway": address,
        "secondary": second,
        "ap_device": ap,
        "primary_label": label,
        "temporary": temporary,
        "primary": sta,
        "primary_id": uid,
        "old_name": name,
        "ssid": ssid(args.ssid),
        "fallback": radio[1],
        AP: str(uuid.uuid4()),
        "legacy": legacy,
        "release_p2p": args.release_p2p,
        "ap_label": "Nexus-AP" if "Nexus-AP" not in names else "Nexus-AP-Router",
        "mobile_label": "Nexus-Mobile"
        if "Nexus-Mobile" not in names
        else "Nexus-Mobile-Router",
    }


def restore(st):
    for unit in st.legacy:
        verify_legacy(unit)
    c = st.config
    if UNIT.exists():
        trusted(UNIT)
        require(
            start_command(UNIT.read_text()) == ["/usr/local/bin/nexus", "_run"],
            "Unexpected service unit. Review it locally.",
        )
        run("systemctl", "daemon-reload")
        run("systemctl", "disable", "--now", UNIT.name)
        UNIT.unlink()
    for u in [c.ap, *(x for x in c.uplinks.values() if x.owned)]:
        profiles.delete(u.uuid)
    if (
        st.old_name != st.primary_label
        and maybe(
            "nmcli",
            "-e",
            "no",
            "-g",
            "connection.id",
            "con",
            "show",
            "uuid",
            c.primary.uuid,
        )
        == st.primary_label
    ):
        run(
            "nmcli",
            "con",
            "modify",
            "uuid",
            c.primary.uuid,
            "connection.id",
            st.old_name,
        )
    run("systemctl", "daemon-reload")
    for name, info in reversed(list(st.legacy.items())):
        if info["enabled"]:
            run("systemctl", "enable", name)
        if info["running"]:
            run("systemctl", "start", name)
    STATE.unlink(missing_ok=True)
    DIR.rmdir()


def uninstall(dry_run):
    st = state.read()
    require(
        not (st.vpn_route or st.vpn_package),
        "Run nexus vpn uninstall before removing Nexus ownership records.",
    )
    if dry_run:
        print(
            "Would remove the AP, managed Wi-Fi profiles and service, then restore legacy services."
        )
        return
    require(
        input("Disconnect Nexus and restore previous services? Type REMOVE: ")
        == "REMOVE",
        "Cancelled.",
    )
    restore(st)


def check_hotspot(plan, phone):
    """Give non-blocking feedback. A saved backup may currently be away."""
    networks = scan(plan["primary"])
    if phone not in networks:
        if any(name.casefold() == phone.casefold() for name in networks):
            print("Hotspot name differs in capitalization. SSIDs are case-sensitive.")
        else:
            print("Hotspot absent from cached results on supported channels.")
    elif any(radio[1] == plan["fallback"] for radio, _ in networks[phone]):
        print(f"Hotspot seen on the primary channel ({plan['fallback']}).")
    else:
        print("Hotspot channel mismatch. Align channels or use another adapter.")


def proposed_state(plan, phone):
    if not phone:
        return State.parse(plan)
    st = State.parse(plan | {"phone": phone, MOBILE: str(uuid.uuid4())})
    check_hotspot(plan, phone)
    return st


def install(args):
    c = plan(args)
    print("Primary:", c["primary"], "  AP:", c["ssid"], "  Gateway:", c["gateway"])
    print("Legacy services to pause:", ", ".join(c["legacy"]) or "none")
    if c["temporary"]:
        print(
            "The temporary test link will be disconnected. Its profile will remain in memory."
        )
    st = proposed_state(c, args.mobile)
    if args.dry_run:
        print("Preflight only. No configuration written.")
        return
    require(
        BIN.exists() and Path(sys.argv[0]).resolve() == BIN,
        "Run the bootstrapped /usr/local/bin/nexus.",
    )
    trusted(BIN.parent, directory=True)
    trusted(BIN)
    if c["legacy"]:
        require(args.migrate, "Use --migrate to pause existing Nexus services.")
    require(sys.stdin.isatty(), "Use an interactive terminal.")
    phone = args.mobile
    if phone is None:
        phone = input("Phone SSID (blank for AP only): ")
        if phone:
            st = proposed_state(c, phone)
    print("AP restart interrupts local clients. Mobile preference may consume data.")
    if args.release_p2p:
        print("Allow releasing the idle Wi-Fi Direct device on driver contention.")
    if input("Type INSTALL to continue: ") != "INSTALL":
        raise RuntimeError("Cancelled.")

    if phone and capability(c["primary"], 2, 1) is False:
        print("Second station unsupported. Saving the phone for a separate adapter.")
    files = {
        st.config.ap.uuid: profiles.text_for(
            st.config.ap, c["ap_label"], profiles.new_ap_password()
        )
    }
    if phone:
        mobile = st.config.uplinks["mobile"]
        files[mobile.uuid] = profiles.text_for(
            mobile,
            c["mobile_label"],
            profiles.password("Phone hotspot password: "),
        )
    require(active(c["primary"]) == c["primary_id"], "Primary changed during setup.")
    DIR.mkdir(mode=0o700)
    try:
        state.save(st, STATE)
    except BaseException:
        DIR.rmdir()
        raise
    try:
        pause(st)
        for uid, content in files.items():
            profiles.load(uid, content)
        if c["old_name"] != c["primary_label"]:
            run(
                "nmcli",
                "con",
                "modify",
                "uuid",
                c["primary_id"],
                "connection.id",
                c["primary_label"],
            )
        write(UNIT, SERVICE, 0o644)
        run("systemctl", "daemon-reload")
        run("systemctl", "enable", "--now", UNIT.name)
        for _ in range(75):
            if (
                active(st.config.ap.interface) == c[AP]
                and maybe("systemctl", "is-active", UNIT.name) == "active"
            ):
                print(
                    "AP active. Verify the phone uplink with nexus router status and nexus router logs."
                )
                return
            time.sleep(1)
        raise RuntimeError(
            "AP did not start within 75s. Inspect journalctl -u nexus-router."
        )
    except (Exception, KeyboardInterrupt):
        print("Install failed. Restoring saved configuration.", file=sys.stderr)
        restore(st)
        raise


def doctor():
    missing = [t for t in TOOLS if not shutil.which(t, path=SAFE_PATH)]
    for t in TOOLS:
        print(f"{t:15} {shutil.which(t, path=SAFE_PATH) or 'missing'}")
    if "iw" not in missing:
        print(maybe("iw", "dev"))
        if "nmcli" not in missing:
            try:
                sta = primary_device(None)
                for stations in (1, 2):
                    result = capability(sta, stations, 1)
                    print(
                        f"{stations} station(s) + AP: "
                        + {True: "advertised", False: "unsupported", None: "unknown"}[
                            result
                        ]
                    )
            except RuntimeError as exc:
                print(exc)
    return int(bool(missing))
