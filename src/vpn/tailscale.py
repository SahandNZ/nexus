"""Tailscale CLI boundary. Never persist raw status, preferences or login URLs."""

import ipaddress
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

from ..core.config import require
from ..system import SAFE_PATH, run

NAME = "Tailscale"
INTERFACE = "tailscale0"
ADMIN = "https://login.tailscale.com/admin/machines"


def installed():
    return bool(shutil.which("tailscale", path=SAFE_PATH))


def probe(*args, timeout=6):
    try:
        return run(*args, timeout=timeout)
    except (RuntimeError, OSError):
        return None


def mapping(raw):
    try:
        value = json.loads(raw or "null")
        if isinstance(value, dict):
            return value
    except ValueError:
        pass
    return {}


def prefs():
    return mapping(probe("tailscale", "get", "--json"))


def advertisements(p):
    value = p.get("advertise-routes")
    if not isinstance(value, str):
        return None
    routes = [ipaddress.ip_network(r) for r in value.split(",") if r]
    require(all(r.prefixlen for r in routes), "Refusing default route changes.")
    return [str(r) for r in routes]


def _strings(row, *keys):
    return all(row.get(key) is None or isinstance(row[key], str) for key in keys)


def _string_list(values):
    return (
        values is None
        or isinstance(values, list)
        and all(isinstance(v, str) for v in values)
    )


def _valid_ips(row):
    values = row.get("TailscaleIPs")
    if not _string_list(values):
        return False
    try:
        for value in values or []:
            ipaddress.ip_address(value)
    except ValueError:
        return False
    return True


def status():
    data = mapping(probe("tailscale", "status", "--json"))
    for key in ("Self", "Peer", "CurrentTailnet"):
        if data.get(key) is not None and not isinstance(data[key], dict):
            return {}
    me = data.get("Self") or {}
    if not (
        _strings(data, "BackendState", "Version")
        and _valid_ips(data)
        and _strings(me, "ID", "HostName", "DNSName")
        and _string_list(me.get("PrimaryRoutes"))
        and _strings(data.get("CurrentTailnet") or {}, "Name")
    ):
        return {}
    for peer in (data.get("Peer") or {}).values():
        if not (
            isinstance(peer, dict)
            and _strings(peer, "Relay", "LastSeen", "HostName", "OS")
            and _valid_ips(peer)
        ):
            return {}
    return data


def peers(data):
    result = []
    for item in (data.get("Peer") or {}).values():
        path = None
        if item.get("Active"):
            if item.get("CurAddr"):
                path = "direct"
            elif item.get("PeerRelay"):
                path = "peer relay"
            elif item.get("Relay"):
                path = "DERP " + item["Relay"]
        seen = item.get("LastSeen") or ""
        result.append(
            dict(
                name=item.get("HostName"),
                ip=(item.get("TailscaleIPs") or [None])[0],
                os=item.get("OS"),
                online=item.get("Online"),
                path=path,
                latency_ms=item.get("LatencyMS"),
                last_seen=seen if seen and not seen.startswith("0001") else None,
            )
        )
    return sorted(result, key=lambda item: str(item["name"]))


def addresses(data):
    return {
        f"ipv{ip.version}": str(ip)
        for ip in map(ipaddress.ip_address, data.get("TailscaleIPs") or [])
    }


def daemon():
    return probe("systemctl", "show", "-p", "ActiveState", "--value", "tailscaled")


def start():
    if daemon() != "active":
        run("systemctl", "start", "tailscaled")


def connect(*, client_mode=False):
    start()
    initial = _client_prefs() if client_mode else None
    data = status()
    if data.get("BackendState") == "Running":
        return
    p = _client_prefs() if client_mode else prefs()
    require(
        p.get("exit-node") == ""
        and p.get("advertise-exit-node") is False
        and p.get("ssh") is False
        and (
            p.get("accept-routes") is False
            or (
                initial is not None
                and initial["accept-routes"] is True
                and p.get("accept-routes") is True
                and data.get("BackendState") == "Stopped"
            )
        ),
        "Check tailscale get --json. Disable exit nodes, route imports and Tailscale SSH first.",
    )
    flags = []
    if data.get("BackendState") == "NeedsLogin":
        require(advertisements(p) == [], "Review existing advertisements before login.")
        flags = ["--accept-dns=false", "--accept-routes=false"]
    else:
        require(
            p.get("accept-dns") is False and data.get("BackendState") == "Stopped",
            "Check DNS preferences and device approval in Tailscale Admin.",
        )
    with subprocess.Popen(
        ["tailscale", "up", "--timeout=120s", *flags],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env={"PATH": SAFE_PATH},
    ) as proc:
        try:
            deadline = time.monotonic() + 130
            shown = False
            while time.monotonic() < deadline:
                try:
                    output, _ = proc.communicate(timeout=1)
                except subprocess.TimeoutExpired as exc:
                    output = (exc.output or b"").decode(errors="replace")
                match = re.search(
                    r"https://login\.tailscale\.com/a/[a-zA-Z0-9_-]+", output
                )
                if match and not shown:
                    print("Authenticate privately:", match.group(), flush=True)
                    shown = True
                if proc.returncode is not None:
                    break
            require(
                proc.returncode == 0,
                "Login incomplete. Check approval or rerun nexus vpn up.",
            )
        finally:
            if proc.poll() is None:
                proc.kill()
    require(
        status().get("BackendState") == "Running",
        "Check nexus vpn doctor and device authorization.",
    )


def change_routes(node, before, after):
    p = prefs()
    require(
        p.get("advertise-exit-node") is False
        and advertisements(p) == before
        and (status().get("Self") or {}).get("ID") == node,
        "Preferences changed or exit node active. Review and retry.",
    )
    run("tailscale", "set", "--advertise-routes=" + ",".join(after))


def verify_routes(node, expected):
    verified = advertisements(prefs())
    require(
        verified is not None
        and set(verified) == set(expected)
        and (status().get("Self") or {}).get("ID") == node,
        "Route verification failed. Inspect tailscale get --json.",
    )


def ping(peer):
    require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.:_-]{0,252}", peer), "Invalid peer.")
    try:
        return run(
            "tailscale",
            "ping",
            "--until-direct=false",
            "--c=3",
            "--timeout=3s",
            peer,
            timeout=14,
        )
    except RuntimeError as exc:
        raise RuntimeError(
            "Unreachable. Check peer name, ACLs and online state. " + str(exc)
        ) from None


def logs(lines, follow):
    require(1 <= lines <= 10000, "Use 1–10000 lines.")
    args = ["journalctl", "-u", "tailscaled", "--no-pager", "-n", str(lines)]
    if follow:
        args.append("-f")
    else:
        for line in run(*args, timeout=12).splitlines():
            print(redact(line))
        return
    with subprocess.Popen(
        args, stdout=subprocess.PIPE, text=True, env={"PATH": SAFE_PATH}
    ) as proc:
        try:
            assert proc.stdout
            for line in proc.stdout:
                print(redact(line), flush=True)
            require(proc.wait() == 0, "Check journal access.")
        finally:
            if proc.poll() is None:
                proc.kill()


def redact(line):
    return (
        "[redacted]"
        if re.search(
            r"https?://|tskey|token|secret|bearer|auth|key[=: ]|password|cookie|credential|private|[\w-]{36,}",
            line,
            re.I,
        )
        else line.rstrip()
    )


def install():
    import platform
    import tempfile

    require(
        platform.system() == "Linux"
        and shutil.which("dpkg", path=SAFE_PATH)
        and shutil.which("apt-get", path=SAFE_PATH)
        and Path("/run/systemd/system").is_dir(),
        "Automatic installation requires systemd and APT on Linux.",
    )
    distro = platform.freedesktop_os_release()
    family = distro.get("ID")
    release = distro.get("VERSION_CODENAME")
    supported = {
        "ubuntu": {"jammy", "noble", "resolute"},
        "debian": {"bookworm", "trixie"},
    }
    arch = run("dpkg", "--print-architecture")
    require(
        release in supported.get(family or "", set())
        and arch in ("amd64", "arm64", "armhf"),
        "Unsupported OS or architecture. Install from https://pkgs.tailscale.com/stable/ first.",
    )
    require(
        not Path("/var/lib/tailscale").exists(),
        "Existing identity detected. Reinstall externally to review saved preferences.",
    )
    run("apt-get", "update", timeout=180)
    run(
        "apt-get",
        "--no-remove",
        "-y",
        "install",
        "ca-certificates",
        "curl",
        timeout=180,
    )
    with tempfile.TemporaryDirectory(dir="/var/tmp") as folder:
        root = Path(folder)
        root.chmod(0o755)
        url = f"https://pkgs.tailscale.com/stable/{family}"
        key = root / "key.gpg"
        source = root / "tailscale.list"
        run(
            "curl",
            "-q",
            "-fsS",
            "--proto",
            "=https",
            f"{url}/{release}.noarmor.gpg",
            "-o",
            str(key),
        )
        key.chmod(0o644)
        source.write_text(f"deb [signed-by={key}] {url} {release} main\n")
        source.chmod(0o644)
        apt = [
            "apt-get",
            "-o",
            f"Dir::Etc::sourcelist={source}",
            "-o",
            "Dir::Etc::sourceparts=-",
            "-o",
            "APT::Get::List-Cleanup=false",
        ]
        run(*apt, "update", "--error-on=any", timeout=180)
        run(*apt, "download", "tailscale", cwd=folder, timeout=240)
        packages = list(root.glob("tailscale_*.deb"))
        require(len(packages) == 1, "Unable to verify Tailscale package selection.")
        run("apt-get", "--no-remove", "-y", "install", str(packages[0]), timeout=240)


def enable():
    run("systemctl", "enable", "--now", "tailscaled")


def disconnect(logout=False):
    run("tailscale", "logout" if logout else "down")


def remove(purge):
    import tempfile

    state = Path("/var/lib/tailscale")
    require(not state.is_symlink(), "Refusing symlinked state.")
    run("systemctl", "stop", "tailscaled")
    # Package scripts can remove state. Never auto-clean the backup on failure.
    tmp = Path(tempfile.mkdtemp(prefix="nexus-vpn-", dir="/var/lib"))
    backup = tmp / "saved"
    if state.exists():
        state.rename(backup)
    try:
        run("dpkg", "--purge" if purge else "--remove", "tailscale", timeout=160)
    except BaseException:
        if backup.exists() and not state.exists():
            backup.rename(state)
        raise
    if backup.exists():
        if purge:
            shutil.rmtree(backup)
        else:
            require(
                not state.exists(), f"Restore saved identity manually from {backup}."
            )
            backup.rename(state)
    tmp.rmdir()


def netcheck():
    return mapping(probe("tailscale", "netcheck", "--format=json", timeout=20))


def _client_prefs():
    p = prefs()
    require(
        advertisements(p) == []
        and p.get("advertise-exit-node") is False
        and p.get("exit-node") == ""
        and p.get("ssh") is False
        and isinstance(p.get("accept-routes"), bool),
        "Client requires readable preferences, no advertised routes, exit node or Tailscale SSH. Check nexus vpn status.",
    )
    return p


def client_connect(hostname=None):
    # Preserve explicit Linux client imports without enabling them during setup.
    connect(client_mode=True)
    current = _client_prefs()
    if hostname and current.get("hostname") != hostname:
        run("tailscale", "set", "--hostname=" + hostname)
        require(
            _client_prefs().get("hostname") == hostname,
            "Unable to verify the peer name.",
        )
