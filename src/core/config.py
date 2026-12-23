"""Validated, secret-free settings and the v0.1 upgrade path."""

import ipaddress
import json
import re
import uuid
from dataclasses import asdict, dataclass, field, replace
from typing import Optional

from ..system import AP, MOBILE


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def interface(value):
    require(
        isinstance(value, str)
        and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,14}", value)
        and value not in ("lo", "all", "default", "auto"),
        "Invalid interface name.",
    )
    return value


def ssid(value):
    require(
        isinstance(value, str)
        and 1 <= len(value.encode()) <= 32
        and value.isprintable()
        and value == value.strip()
        and not any(c in value for c in ";\\"),
        "Use a printable SSID of 1–32 bytes without semicolon, backslash or edge spaces.",
    )
    return value


def identifier(value):
    require(
        isinstance(value, str) and str(uuid.UUID(value)) == value,
        "Invalid connection UUID.",
    )
    return value


def link_name(value):
    require(
        isinstance(value, str)
        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", value),
        "Use 1–32 letters, digits, hyphens or underscores for an uplink name.",
    )
    return value


def usable_unicast(ip):
    return not (
        ip.is_loopback
        or ip.is_multicast
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_unspecified
    )


def gateway(value):
    require(
        isinstance(value, str) and "/" in value,
        "Supply the gateway with an IPv4 prefix.",
    )
    g = ipaddress.IPv4Interface(value)
    require(
        8 <= g.network.prefixlen <= 30
        and g.ip not in (g.network.broadcast_address, g.network.network_address)
        and usable_unicast(g.ip),
        "Invalid IPv4 LAN gateway or prefix.",
    )
    return g


def integer(value, low, high, key):
    require(
        type(value) is int and low <= value <= high,
        f"{key} must be an integer between {low} and {high}.",
    )


@dataclass
class Link:
    uuid: str
    interface: str
    ssid: str
    priority: int = 100
    enabled: bool = True
    metered: bool = False
    kind: str = "wifi"
    owned: bool = True


@dataclass
class AccessPoint:
    uuid: str
    ssid: str
    interface: str = AP
    gateway: str = "10.42.0.1/24"
    enabled: bool = True
    channel: int = 6
    sync: bool = True
    security: str = "wpa2-ccmp"

    def __post_init__(self):
        self.gateway = str(gateway(self.gateway))

    @property
    def radio(self):
        return ("bg" if self.channel <= 13 else "a", self.channel)


@dataclass
class Monitoring:
    interval: int = 5
    discovery_interval: int = 30
    window: int = 30
    failures: int = 2
    targets: list[str] = field(default_factory=lambda: ["1.1.1.1", "8.8.8.8"])


@dataclass
class Routing:
    mode: str = "auto"
    manual: str = ""
    strict: bool = False
    switch_threshold: float = 0.20
    metered_penalty: int = 0


@dataclass
class VPN:
    provider: str = "tailscale"
    enabled: bool = False
    subnet_router: bool = False
    advertise_lan: bool = True
    accept_routes: bool = False
    accept_dns: bool = False
    exit_node: bool = False

    def validate(self):
        require(
            self.provider == "tailscale"
            and all(
                type(v) is bool for k, v in asdict(self).items() if k != "provider"
            ),
            "Invalid VPN provider or boolean.",
        )
        require(
            not (self.exit_node or self.accept_dns or self.accept_routes),
            "Nexus cannot select exit nodes or import DNS or routes.",
        )


@dataclass
class Config:
    ap: AccessPoint
    uplinks: dict[str, Link]
    secondary: str = MOBILE
    release_p2p: bool = False
    monitoring: Monitoring = field(default_factory=Monitoring)
    routing: Routing = field(default_factory=Routing)
    log_level: str = "INFO"
    vpn: VPN = field(default_factory=VPN)

    @property
    def primary(self):
        return self.uplinks["home"]

    def get_link(self, name):
        require(name in self.uplinks, "Unknown uplink. Run nexus router wan list.")
        return self.uplinks[name]

    def validate(self):
        a, m, r = self.ap, self.monitoring, self.routing
        require(
            isinstance(self.uplinks, dict)
            and "home" in self.uplinks
            and not self.primary.owned
            and self.primary.kind == "wifi",
            "Missing external home Wi-Fi profile.",
        )
        require(
            len(
                {
                    interface(a.interface),
                    interface(self.secondary),
                    interface(self.primary.interface),
                }
            )
            == 3,
            "Primary, AP and secondary devices must be distinct.",
        )
        ids = {identifier(a.uuid)}
        ssid(a.ssid)
        self.vpn.validate()
        gateway(a.gateway)
        require(a.security == "wpa2-ccmp", "Supported AP security is wpa2-ccmp.")
        integer(a.channel, 1, 48, "ap.channel")
        require(
            a.channel <= 13 or a.channel in (36, 40, 44, 48), "Unsupported AP channel."
        )
        require(
            self.log_level in ("DEBUG", "INFO", "WARNING", "ERROR"),
            "Invalid log level.",
        )
        flags = [a.enabled, a.sync, r.strict, self.release_p2p]
        for name, u in self.uplinks.items():
            link_name(name)
            require(identifier(u.uuid) not in ids, "Duplicate profile UUID.")
            ids.add(u.uuid)
            require(
                interface(u.interface) != a.interface,
                "An uplink cannot use the AP device.",
            )
            require(
                u.kind in ("wifi", "ethernet")
                and (name == "home" or (u.kind == "wifi") == u.owned),
                "Invalid uplink type or ownership.",
            )
            if name != "home":
                require(
                    u.interface != self.primary.interface,
                    "The home interface is reserved.",
                )
                if u.kind == "wifi":
                    require(ssid(u.ssid) != a.ssid, "AP and uplink SSIDs must differ.")
                else:
                    require(
                        u.ssid == "" and u.interface != self.secondary,
                        "Ethernet requires its own device.",
                    )
            else:
                require(
                    u.ssid == "" or ssid(u.ssid) != a.ssid,
                    "AP and home SSIDs must differ.",
                )
            integer(u.priority, 0, 65535, "priority")
            flags.extend([u.enabled, u.metered, u.owned])
        require(
            all(type(x) is bool for x in flags), "Boolean values must be true or false."
        )
        for k, low, high in [
            ("interval", 1, 300),
            ("window", 1, 3600),
            ("discovery_interval", 5, 3600),
            ("failures", 2, 10),
        ]:
            integer(getattr(m, k), low, high, k)
        require(
            isinstance(m.targets, list)
            and 2 <= len(m.targets) <= 6
            and all(
                isinstance(x, str) and str(ipaddress.IPv4Address(x)) == x
                for x in m.targets
            )
            and len(set(m.targets)) == len(m.targets),
            "Use 2–6 distinct IPv4 probe targets.",
        )
        require(
            type(r.switch_threshold) in (float, int) and 0 < r.switch_threshold < 1,
            "switch_threshold must be between 0 and 1.",
        )
        integer(r.metered_penalty, 0, 10000, "metered_penalty")
        require(
            r.mode in ("auto", "manual") and isinstance(r.manual, str),
            "Invalid routing mode.",
        )
        if r.mode == "manual":
            require(
                self.get_link(r.manual).enabled,
                "Manual uplink must be enabled. Use nexus router wan auto first.",
            )
        else:
            require(not r.manual, "Auto mode cannot have a pinned uplink.")
        return self

    @classmethod
    def parse(cls, data):
        try:
            values = dict(data)
            values["ap"] = AccessPoint(**values["ap"])
            values["uplinks"] = {k: Link(**v) for k, v in values["uplinks"].items()}
            values["vpn"] = VPN(**values.get("vpn", {}))
            values["routing"] = Routing(**values.get("routing", {}))
            values["monitoring"] = Monitoring(**values.get("monitoring", {}))
            return cls(**values).validate()
        except (TypeError, KeyError, AttributeError) as exc:
            raise RuntimeError(
                "Invalid configuration structure or unknown field."
            ) from exc

    def value(self, key):
        item = asdict(self)
        for part in key.split("."):
            require(
                isinstance(item, dict) and part in item, "Unknown configuration key."
            )
            item = item[part]
        return item

    def update(self, key, raw):
        require(
            key
            in {
                "vpn.advertise_lan",
                "ap.ssid",
                "ap.channel",
                "ap.sync",
                "ap.gateway",
                "ap.enabled",
                "routing.mode",
                "routing.strict",
                "routing.switch_threshold",
                "routing.metered_penalty",
                "log_level",
                "release_p2p",
            }
            or key.startswith("monitoring."),
            "Unknown or protected key. Use nexus router wan commands for profiles.",
        )
        previous = self.value(key)
        value = raw if isinstance(previous, str) else json.loads(raw)
        section, _, attr = key.rpartition(".")
        changes = {attr: value}
        if key == "routing.mode":
            require(
                value == "auto", "Select manual mode with nexus router wan switch NAME."
            )
            changes["manual"] = ""
        if section:
            changes = {section: replace(getattr(self, section), **changes)}
        replace(self, **changes).validate()
        for name, new_value in changes.items():
            setattr(self, name, new_value)


@dataclass
class State:
    config: Config
    old_name: str
    primary_label: str
    legacy: dict
    temporary: Optional[str] = None
    version: int = 2
    vpn_package: bool = False
    vpn_route: str = ""
    vpn_node: str = ""

    def validate(self):
        self.config.validate()
        require(
            type(self.vpn_package) is bool
            and isinstance(self.vpn_route, str)
            and isinstance(self.vpn_node, str)
            and bool(self.vpn_node) == bool(self.vpn_route),
            "Invalid VPN ownership.",
        )
        if self.vpn_route:
            require(
                self.vpn_route == str(gateway(self.config.ap.gateway).network),
                "Disable managed VPN routes before changing LAN.",
            )
        require(
            self.version == 2 and isinstance(self.legacy, dict),
            "Unsupported state version or migration data.",
        )
        for unit, info in self.legacy.items():
            require(
                unit in ("nexus-wan.service", "nexus-wifi.service")
                and isinstance(info, dict)
                and all(type(info.get(k)) is bool for k in ("running", "enabled")),
                "Unknown legacy service or status.",
            )
        require(
            isinstance(self.old_name, str)
            and self.old_name.isprintable()
            and bool(self.old_name),
            "Invalid original profile label.",
        )
        ssid(self.primary_label)
        if self.temporary:
            identifier(self.temporary)
        return self

    @classmethod
    def parse(cls, d):
        try:
            require(isinstance(d, dict), "Invalid installation state.")
            if "version" in d:
                return cls(**(d | {"config": Config.parse(d["config"])})).validate()
            # v0.1 kept UUIDs under literal device names.
            # The old release always wrote the same shared gateway into its keyfile.
            ap = AccessPoint(
                d[AP],
                d["ssid"],
                d.get("ap_device", AP),
                d.get("gateway", "192.168.50.1/24"),
                channel=d.get("fallback", 6),
            )
            second = d.get("secondary", MOBILE)
            links = {
                "home": Link(
                    d["primary_id"], d["primary"], d.get("home_ssid", ""), owned=False
                )
            }
            if d.get(MOBILE):
                links["mobile"] = Link(d[MOBILE], second, d["phone"], 200, metered=True)
            config = Config(ap, links, second, d.get("release_p2p", False))
            return cls(
                config,
                d["old_name"],
                d["primary_label"],
                d["legacy"],
                d.get("temporary"),
            ).validate()
        except (KeyError, AttributeError, TypeError) as exc:
            raise RuntimeError("Incomplete or unknown installation state.") from exc
