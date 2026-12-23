"""Secrets are read only from a terminal and live only in NM keyfiles."""

import configparser
import getpass
import hashlib
import os
import re
import sys
import warnings
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

from ..core.config import AccessPoint, identifier, interface, require, ssid
from ..system import KEYS, maybe, run, trusted, write

RUNTIME_KEYS = Path("/run/NetworkManager/system-connections")


def password(label):
    require(sys.stdin.isatty(), "A terminal is required for hidden password entry.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(label)
        except getpass.GetPassWarning:
            raise RuntimeError(
                "Cannot hide input. Use an interactive terminal."
            ) from None


def validate_password(password):
    require(
        8 <= len(password) <= 63 and password.isascii() and password.isprintable(),
        "Use 8–63 printable ASCII characters for WPA2.",
    )


def new_ap_password():
    first = password("New AP password: ")
    validate_password(first)
    require(
        first == password("Confirm AP password: "),
        "Passwords do not match. No changes made.",
    )
    return first


def credential(name, password):
    validate_password(password)
    return hashlib.pbkdf2_hmac(
        "sha1", password.encode(), ssid(name).encode(), 4096, 32
    ).hex()


def path(uid):
    return KEYS / f"nexus-router-{identifier(uid)}.nmconnection"


class _Keyfile(configparser.ConfigParser):
    def optionxform(self, optionstr: str) -> str:
        # NetworkManager keys are case-sensitive.
        return optionstr


def _profile(text, uid):
    profile = _Keyfile(interpolation=None, delimiters=("=",), comment_prefixes=("#",))
    try:
        profile.read_string(text)
    except configparser.Error:
        # Parser diagnostics may include key material.
        raise RuntimeError("Invalid NetworkManager profile.") from None
    require(
        not profile.defaults()
        and profile.get("connection", "uuid", fallback=None) == uid,
        "Unexpected profile UUID.",
    )
    return profile


def _stored_key(profile):
    key = profile.get("wifi-security", "psk", fallback=None)
    require(key, "Profile needs a new password.")
    return key


def _decode_passphrase(key):
    # NetworkManager keyfiles use GLib string escaping.
    require(re.fullmatch(r"(?:[^\\]|\\[\\s])*", key), "Unsupported keyfile escape.")
    value = re.sub(r"\\([\\s])", lambda m: " " if m[1] == "s" else "\\", key)
    validate_password(value)
    return value


def ap_password(ap):
    f = path(ap.uuid)
    trusted(f, private=True)
    profile = _profile(f.read_text(), ap.uuid)
    require(
        isinstance(ap, AccessPoint)
        and profile.get("wifi", "mode", fallback=None) == "ap"
        and profile.get("wifi", "ssid", fallback=None) == ap.ssid,
        "Unexpected AP profile.",
    )
    key = _stored_key(profile)
    require(
        not re.fullmatch(r"[0-9a-fA-F]{64}", key),
        "Only a derived key is stored. Run nexus router ap password reset once.",
    )
    return _decode_passphrase(key)


def render(u, label, secret):
    ap = isinstance(u, AccessPoint)
    mode = "ap" if ap else "infrastructure"
    ip = (
        "method=shared\naddress1=" + u.gateway + "\nnever-default=true"
        if ap
        else "method=auto\nroute-metric=900\ndns-priority=150"
    )
    extra = "" if ap else ("metered=1" if u.metered else "metered=2")
    ciphers = "pairwise=ccmp;\ngroup=ccmp;" if ap else ""
    radio = ""
    if ap:
        radio = f"band={u.radio[0]}\nchannel={u.channel}\n"
    if not re.fullmatch(r"[0-9a-f]{64}", secret):
        require(ap, "Invalid PSK in the managed keyfile.")
        _decode_passphrase(secret)
    require(re.fullmatch(r"[A-Za-z0-9_-]{1,48}", label), "Invalid profile label.")
    return f"""[connection]
id={label}
uuid={identifier(u.uuid)}
type=wifi
interface-name={interface(u.interface)}
autoconnect=false
{extra}

[wifi]
mode={mode}
{radio}ssid={ssid(u.ssid)}

[wifi-security]
key-mgmt=wpa-psk
proto=rsn;
{ciphers}
psk={secret}

[ipv4]
{ip}

[ipv6]
method=disabled
"""


def text_for(u, label=None, pw=None):
    if not label:
        f = path(u.uuid)
        trusted(f, private=True)
        profile = _profile(f.read_text(), u.uuid)
        label = profile.get("connection", "id", fallback=None)
        require(label, "Profile label missing.")
        if pw is None:
            return render(u, label, _stored_key(profile))
    require(pw is not None, "Password required for a new Wi-Fi profile.")
    if isinstance(u, AccessPoint):
        validate_password(pw)
        return render(u, label, pw.replace("\\", "\\\\").replace(" ", "\\s"))
    return render(u, label, credential(u.ssid, pw))


def load(uid, content):
    f = path(uid)
    write(f, content)
    run("nmcli", "con", "load", str(f))
    require(
        run("nmcli", "-g", "connection.uuid", "con", "show", "uuid", uid) == uid,
        "Profile failed to load.",
    )


def _selected_file(uid):
    rows = run("nmcli", "-t", "-e", "no", "-f", "UUID,FILENAME", "con", "show")
    names = [
        line.partition(":")[2]
        for line in rows.splitlines()
        if line.startswith(uid + ":")
    ]
    require(len(names) == 1 and names[0], "Cannot identify the active AP profile file.")
    return Path(names[0])


@contextmanager
def _sync_runtime(ap, content):
    """Older versions set the channel with --temporary, shadowing /etc until reboot."""
    selected = _selected_file(ap.uuid)
    if selected == path(ap.uuid):
        yield
        return
    require(
        selected.parent == RUNTIME_KEYS and selected.suffix == ".nmconnection",
        "Unexpected NetworkManager AP profile path.",
    )
    trusted(RUNTIME_KEYS, directory=True)
    trusted(selected, private=True)
    previous = selected.read_text()
    profile = _profile(previous, ap.uuid)
    require(
        profile.get("connection", "interface-name", fallback=None) == ap.interface
        and profile.get("wifi", "mode", fallback=None) == "ap",
        "Refusing to change an unrelated runtime profile.",
    )
    # Retain NetworkManager's link to the persistent file on older installations.
    metadata = re.search(r"(?ms)^\[\.nmmeta\]\n.*?(?=^\[|\Z)", previous)
    updated = content + ("\n" + metadata[0] if metadata else "")
    try:
        write(selected, updated)
        run("nmcli", "con", "load", str(selected))
        require(
            _selected_file(ap.uuid) in (selected, path(ap.uuid)),
            "AP profile changed during activation.",
        )
        yield
    except BaseException:
        write(selected, previous)
        run("nmcli", "con", "load", str(selected))
        raise


@contextmanager
def prepared_ap(ap, radio):
    """Use the station channel while retaining the configured offline fallback."""
    selected = replace(ap, channel=radio[1])
    require(selected.radio == radio, "Invalid AP band.")
    content = text_for(selected)
    with change(ap.uuid, content), _sync_runtime(ap, content):
        yield


def delete(uid):
    f = path(uid)
    if f.exists():
        trusted(f, private=True)
        _profile(f.read_text(), uid)
    if maybe("nmcli", "-g", "connection.uuid", "con", "show", "uuid", uid) == uid:
        run("nmcli", "con", "delete", "uuid", uid)
    f.unlink(missing_ok=True)


@contextmanager
def change(uid, content, *, new=False):
    f = path(uid)
    if (
        content is None
        and not os.path.lexists(f)
        and not maybe("nmcli", "-g", "connection.uuid", "con", "show", "uuid", uid)
    ):
        # A stale entry with no remaining keyfile or NM profile needs only a state change.
        yield
        return
    if new:
        require(
            not os.path.lexists(f)
            and not maybe("nmcli", "-g", "connection.uuid", "con", "show", "uuid", uid),
            "Profile already exists.",
        )
        before = None
    else:
        trusted(f, private=True)
        before = f.read_text()
        _profile(before, uid)
    try:
        if content is None:
            delete(uid)
        else:
            load(uid, content)
        yield
    except BaseException:
        if before is None:
            delete(uid)
        else:
            load(uid, before)
        raise
