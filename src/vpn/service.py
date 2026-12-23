"""VPN orchestration is deliberately outside the failover loop."""

from dataclasses import asdict

from ..core import state
from ..core.config import require
from ..services.status import snapshot, stale
from . import PROVIDERS, client, network


def provider():
    return PROVIDERS["tailscale"]


def context():
    if client.standalone():
        try:
            enabled = client.read()["enabled"]
        except PermissionError:
            # Early WSL installations used a root-only parent directory.
            enabled = None
        return {}, dict(enabled=enabled, subnet_router=False)
    try:
        c = state.read().config
        return asdict(c.ap), asdict(c.vpn)
    except (RuntimeError, OSError):
        public = snapshot()
        return public.get("ap") or {}, dict(
            enabled=public.get("vpn_enabled"),
            subnet_router=public.get("vpn_subnet_router"),
        )


def info():
    p = provider()
    installed = p.installed()
    data = p.status() if installed else {}
    prefs = p.prefs() if installed else {}
    me = data.get("Self") or {}
    backend = data.get("BackendState")
    auth = {
        "Running": "Authenticated",
        "NeedsLogin": "Logged out",
        "NeedsMachineAuth": "Approval pending",
        "Starting": "Starting",
    }.get(backend or "")
    if backend == "Stopped" and me.get("ID"):
        auth = "Authenticated"
    peers = p.peers(data) if "Peer" in data else None
    ap, desired = context()
    try:
        subnet = str(network.lan(ap))
    except (KeyError, ValueError, RuntimeError):
        subnet = None
    routes = p.advertisements(prefs)
    primary = me.get("PrimaryRoutes")
    version = data.get("Version")
    if installed and not version:
        raw = p.probe("tailscale", "version")
        version = raw.splitlines()[0] if raw else None
    return dict(
        provider=p.NAME,
        mode="client" if client.standalone() else "router",
        installed=installed,
        version=version,
        daemon=p.daemon() if installed else None,
        authentication=auth,
        connection=backend,
        hostname=me.get("HostName"),
        tailnet=(data.get("CurrentTailnet") or {}).get("Name"),
        ipv4=None,
        ipv6=None,
        magic_dns=me.get("DNSName"),
        online_peers=sum(row["online"] is True for row in peers)
        if peers is not None
        else None,
        total_peers=len(peers) if peers is not None else None,
        lan=subnet,
        advertised_routes=routes,
        subnet_router=subnet in routes if routes is not None and subnet else None,
        active_routes=primary,
        approval="Active" if subnet and subnet in (primary or []) else None,
        accept_routes=prefs.get("accept-routes"),
        accept_dns=prefs.get("accept-dns"),
        exit_node=prefs.get("exit-node") if prefs.get("exit-node") != "" else False,
        advertise_exit_node=prefs.get("advertise-exit-node"),
        active_wan=network.wan(),
        health=data.get("Health"),
        desired=desired,
    ) | p.addresses(data)


def route_report():
    report = info()
    keys = (
        "lan",
        "advertised_routes",
        "subnet_router",
        "active_routes",
        "approval",
        "accept_routes",
        "desired",
    )
    return {key: report[key] for key in keys} | {
        "conflicts": network.conflicts(context()[0]) if report["lan"] else None
    }


def save_routes(st, node, before, after):
    """Keep the provider and the local record of route ownership in sync."""
    if before == after:
        state.save(st)
        return
    p = provider()
    p.change_routes(node, before, after)
    try:
        p.verify_routes(node, after)
        state.save(st)
    except BaseException:
        # Never roll back a different device or another editor's route list.
        try:
            current_node = (p.status().get("Self") or {}).get("ID")
            current = p.advertisements(p.prefs())
            require(
                current_node == node
                and current is not None
                and set(current) in (set(before), set(after)),
                "VPN preferences changed during rollback.",
            )
            if set(current) != set(before):
                p.change_routes(node, current, before)
                p.verify_routes(node, before)
        except (RuntimeError, ValueError, OSError) as exc:
            raise RuntimeError(
                "Could not save or restore VPN routes. Please inspect nexus vpn routes before retrying."
            ) from exc
        raise


def routes(enable):
    require(
        not client.standalone(),
        "WSL is a client. Run route management on the Nexus router.",
    )
    p = provider()
    # Collect slow network observations without blocking router health checks.
    snapshot_state = state.read()
    route = network.guard(snapshot_state.config) if enable else None
    with state.locked(snapshot_state) as st:
        c = st.config
        if not enable and not st.vpn_route:
            c.vpn.subnet_router = False
            state.save(st)
            return
        data = p.status()
        node = (data.get("Self") or {}).get("ID")
        require(
            node and (not st.vpn_node or node == st.vpn_node),
            "Check active Tailscale identity before editing routes.",
        )
        before = p.advertisements(p.prefs())
        require(
            before is not None,
            "Cannot read advertisements. Upgrade Tailscale or check permissions.",
        )
        after = before
        if enable:
            require(data.get("BackendState") == "Running", "Run nexus vpn up first.")
            assert route is not None
            require(
                not st.vpn_route or route == st.vpn_route,
                "Disable the previous route first.",
            )
            if route not in before:
                after = [*before, route]
                st.vpn_route, st.vpn_node = route, node
        else:
            after = [r for r in before if r != st.vpn_route]
            st.vpn_route = st.vpn_node = ""
        c.vpn.subnet_router = enable
        save_routes(st, node, before, after)
    if enable:
        print(
            "Review access controls and approve",
            route,
            "in",
            p.ADMIN,
            "→ Edit route settings.",
        )


def install():
    p = provider()
    standalone = client.standalone()
    if standalone:
        client.preflight()
        owned = client.read()["package"]
    else:
        owned = state.read().vpn_package
    if not p.installed():
        p.install()
        owned = True
        if standalone:
            client.save(package=True)
        else:
            with state.locked() as st:
                st.vpn_package = True
                state.save(st)
    if owned:
        p.enable()
    else:
        p.start()


def connection(action, hostname=None):
    if client.standalone():
        p = provider()
        require(p.installed(), "Run nexus vpn install first.")
        if action == "up":
            if hostname is not None:
                client.validate_name(hostname)
            client.preflight()
            p.client_connect(hostname)
        else:
            p.disconnect(action == "logout")
        client.save(enabled=action == "up")
        return
    require(hostname is None, "--hostname is only for a WSL client.")
    state.read()
    p = provider()
    require(p.installed(), "Run nexus vpn install first.")
    if action == "up":
        p.connect()
    else:
        if action == "logout":
            routes(False)
        p.disconnect(action == "logout")
    with state.locked() as st:
        st.config.vpn.enabled = action == "up"
        state.save(st)


def uninstall(purge):
    p = provider()
    if client.standalone():
        owned = client.read()["package"]
        require(not purge or owned, "Cannot purge an external installation.")
        if owned:
            p.remove(purge)
        else:
            print("External installation and login retained.")
        client.FILE.unlink(missing_ok=True)
        return
    st = state.read()
    require(not purge or st.vpn_package, "Cannot purge an external installation.")
    routes(False)
    if st.vpn_package:
        p.remove(purge)
    else:
        print("External installation and login retained.")
    with state.locked() as st:
        st.vpn_package = False
        st.config.vpn = type(st.config.vpn)()
        state.save(st)


def doctor():
    p = provider()
    r = info()
    checks = []

    def check(name, value, hint, warning=False):
        level = (
            "UNKNOWN"
            if value is None
            else "PASS"
            if value
            else "WARN"
            if warning
            else "FAIL"
        )
        checks.append(
            dict(level=level, check=name, hint="" if level == "PASS" else hint)
        )

    check("Installed", r["installed"], "Run nexus vpn install.")
    check("Daemon", r["daemon"] == "active", "Check systemctl status tailscaled.")
    check(
        "Authentication",
        r["authentication"] == "Authenticated" if r["authentication"] else None,
        "Run nexus vpn up and review device approval.",
    )
    check(
        "Connected", r["connection"] == "Running", "Run nexus vpn up or inspect logs."
    )
    interfaces = network.rows("link", "show")
    names = [i.get("ifname", "") for i in interfaces or []]
    check(
        "VPN interface",
        p.INTERFACE in names if interfaces else None,
        "Check TUN and tailscaled.",
    )
    check("Address", bool(r["ipv4"] or r["ipv6"]), "Check login and IP allocation.")
    check(
        "Internet",
        network.read("ping", "-c", "1", "-W", "3", "1.1.1.1") is not None,
        "Check WAN or blocked ICMP.",
        True,
    )
    check(
        "DNS",
        network.read("getent", "hosts", "login.tailscale.com") is not None,
        "Check the system resolver.",
    )
    net = p.netcheck() if r["installed"] else {}
    check("UDP", net.get("UDP"), "Check outbound UDP. DERP may be needed.", True)
    check(
        "DERP",
        bool(net.get("RegionLatency") or net.get("PreferredDERP")) if net else None,
        "Check outbound HTTPS and tailscale netcheck.",
        True,
    )
    check(
        "NAT mapping stable",
        not net["MappingVariesByDestIP"]
        if isinstance(net.get("MappingVariesByDestIP"), bool)
        else None,
        "Run tailscale netcheck. Direct paths may be limited.",
        True,
    )
    if client.standalone():
        check(
            "No local advertisements",
            r["advertised_routes"] == []
            if r["advertised_routes"] is not None
            else None,
            "Review nexus vpn routes.",
        )
        check(
            "No exit node",
            r["exit_node"] is False and r["advertise_exit_node"] is False
            if r["exit_node"] is not None
            else None,
            "Review nexus vpn status.",
        )
        check(
            "Internet outside VPN",
            r["active_wan"] != p.INTERFACE if r["active_wan"] else None,
            "Check the WSL default route.",
        )
        units = [
            network.read("systemctl", "show", "-p", "ActiveState", "--value", unit)
            for unit in ("ssh.service", "ssh.socket", "sshd.service")
        ]
        check(
            "OpenSSH service or socket active",
            "active" in units if any(units) else None,
            "Check the existing OpenSSH service and access policy.",
            True,
        )
        check(
            "WSL TUN",
            network.read("test", "-c", "/dev/net/tun") is not None,
            "Check WSL2 kernel support.",
        )
        return checks
    check(
        "IPv4 forwarding",
        network.forwarding(),
        "Check NetworkManager shared mode.",
        True,
    )
    check("LAN", bool(r["lan"]), "Verify nexus router lan gateway.", True)
    overlaps = network.conflicts(context()[0]) if r["lan"] else None
    check(
        "No conflicting routes",
        not overlaps if overlaps is not None else None,
        "Check nexus vpn routes and overlapping networks.",
    )
    check(
        "Firewall",
        network.firewall(),
        "Inspect nftables and iptables FORWARD rules as root.",
        True,
    )
    check(
        "LAN advertisement matches intent",
        r["subnet_router"] == r["desired"]["subnet_router"]
        if r["subnet_router"] is not None and r["desired"]["subnet_router"] is not None
        else None,
        "Review nexus vpn routes.",
        True,
    )
    if r["subnet_router"]:
        check(
            "Route approval",
            True if r["approval"] else None,
            "Verify route approval in Tailscale Admin.",
            True,
        )
    active = r["active_wan"]
    report = snapshot()
    uplinks = {} if stale(report) else report.get("uplinks", {})
    selected = uplinks.get(report.get("active"), {})
    on_path = None
    if uplinks and active:
        on_path = bool(
            selected.get("enabled")
            and selected.get("connected")
            and selected.get("active")
            and selected.get("interface") == active
        )
    check(
        "WAN and failover",
        selected.get("healthy") if on_path else on_path,
        "Check nexus router wan status and link health.",
        True,
    )
    check(
        "Internet route through Nexus WAN",
        False
        if active == p.INTERFACE or r["exit_node"]
        else on_path
        if r["exit_node"] is False
        else None,
        "Inspect ip rule, route get and exit-node selection.",
    )
    check(
        "No other tunnels detected",
        not any(n.startswith(("tun", "wg", "vpn", "zt")) for n in names)
        if interfaces
        else None,
        "Review other VPN policies.",
        True,
    )
    return checks
