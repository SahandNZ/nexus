"""Shared human and JSON output."""

import json
from datetime import datetime, timezone

from ..services.status import stale


def emit(value, as_json, indent=0):
    if as_json:
        print(json.dumps(value, indent=2, allow_nan=False, ensure_ascii=True))
    elif isinstance(value, dict):
        for k, v in value.items():
            print(" " * indent + str(k).replace("_", " ") + ":", end=" ")
            if (
                isinstance(v, dict)
                or isinstance(v, list)
                and any(isinstance(x, dict) for x in v)
            ):
                print()
                emit(v, False, indent + 2)
            else:
                print(
                    "—"
                    if v is None or v == []
                    else ", ".join(map(str, v))
                    if isinstance(v, list)
                    else v
                )
    elif isinstance(value, list):
        for row in value:
            emit(row, False, indent)
        if not value:
            print(" " * indent + "None")
    else:
        print(value)


def status_text(report):
    ap = report["ap"]
    checked = report["last_check"]
    outdated = stale(report)
    mode = report["mode"] or "unknown"
    if mode == "manual":
        mode += f" ({report['manual']}, {'strict' if report['strict'] else 'fallback enabled'})"
    print(f"Nexus {report['version']}   {report['service']}   boot {report['boot']}")
    print(f"WAN    {report['active'] or 'unconfirmed'}   {mode}")
    if ap:
        print(f"LAN    {ap.get('gateway', '—')}   {ap.get('interface', '—')}")
        print(
            f"Wi-Fi  {ap.get('ssid', '—')}   {'up' if ap.get('connected') else 'down'}   clients {ap.get('client_count')}"
        )
    print("Route ", report["path"] or "unavailable")
    if report["uplinks"]:
        print("\nWAN connections")
    for name, u in report["uplinks"].items():
        flags = [s for s in ("active", "available", "connected", "metered") if u.get(s)]
        if not u.get("enabled"):
            flags.append("disabled")
        if outdated:
            flags.append("STALE")
        elif u.get("healthy") is not None:
            flags.append("healthy" if u["healthy"] else "unhealthy")
        print(f"  {name} ({u['interface']})   {', '.join(flags) or 'saved'}")
        if u.get("connected"):
            print(
                f"    {', '.join(u['ipv4']) or 'no IP'}   via {u['gateway'] or '—'}   metric {u['metric']}"
            )
            if u["channel"]:
                print(
                    f"    channel {u['channel']} / {u['frequency_mhz']} MHz   signal {u['signal_dbm']} dBm"
                )
            if u["loss"] is not None:
                print(
                    f"    RTT {u['latency_ms']} ms   loss {u['loss']:.1%}   variation {u['variation_ms']} ms   score {u['score']}"
                )
    if report["links"]:
        print("\nInterfaces")
        for item in report["links"]:
            print("  {device:15} {state:22} {ipv4:21} {profile}".format(**item))
    print(
        "\nLast check   ",
        datetime.fromtimestamp(checked, timezone.utc).isoformat()
        if checked
        else "waiting for the service",
    )
    for key in ("decision", "last_failover", "error"):
        if report[key]:
            print(key.replace("_", " ").capitalize().ljust(13), report[key])
