"""Secrets are read only from a terminal and live only in NM keyfiles."""

import getpass
import hashlib
import os
import re
import sys
import warnings
from contextlib import contextmanager

from ..core.config import AccessPoint, identifier, interface, require, ssid
from ..system import KEYS, maybe, run, trusted, write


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


def _stored_key(text):
    keys = re.findall(r"^psk=(.*)$", text, re.M)
    require(len(keys) == 1, "Profile needs a new password.")
    return keys[0]


def _decode_passphrase(key):
    # NetworkManager keyfiles use GLib string escaping.
    require(re.fullmatch(r"(?:[^\\]|\\[\\s])*", key), "Unsupported keyfile escape.")
    value = re.sub(r"\\([\\s])", lambda m: " " if m[1] == "s" else "\\", key)
    validate_password(value)
    return value


def ap_password(ap):
    f = path(ap.uuid)
    trusted(f, private=True)
    text = f.read_text()
    require(
        isinstance(ap, AccessPoint)
        and f"uuid={ap.uuid}\n" in text
        and "\nmode=ap\n" in text
        and f"\nssid={ap.ssid}\n" in text,
        "Unexpected AP profile.",
    )
    key = _stored_key(text)
    require(
        not re.fullmatch(r"[0-9a-fA-F]{64}", key),
        "Only a derived key is stored. Run nexus ap password reset once.",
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
ssid={ssid(u.ssid)}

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
        text = f.read_text()
        require(f"uuid={u.uuid}\n" in text, "Unexpected keyfile UUID.")
        match = re.search(r"^id=(.+)$", text, re.M)
        if not match:
            raise RuntimeError("Profile label missing.")
        label = match[1]
        if pw is None:
            return render(u, label, _stored_key(text))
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


def delete(uid):
    f = path(uid)
    if f.exists():
        trusted(f, private=True)
        require(f"uuid={uid}\n" in f.read_text(), "Keyfile UUID mismatch.")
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
        require(f"uuid={uid}\n" in before, "Unexpected profile UUID.")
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
