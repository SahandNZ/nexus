"""Responsive terminal presentation for nexus watch."""

import os
import sys
import time
import unicodedata

from ..services.traffic import Traffic


def clip(text, width):
    """Drop control sequences and fit text to terminal cells."""
    chars = []
    for char in text:
        if not char.isprintable():
            char = " "
        width -= 2 if unicodedata.east_asian_width(char) in ("F", "W") else 1
        if width < 0:
            break
        chars.append(char)
    return "".join(chars)


def size(value):
    if value is None:
        return "—"
    for suffix in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or suffix == "TiB":
            return f"{value:.0f} {suffix}" if suffix == "B" else f"{value:.1f} {suffix}"
        value /= 1024


def value_or_dash(value):
    return "—" if value is None else value


def link_label(link):
    if not link["enabled"]:
        return "disabled"
    if not link["connected"]:
        return "offline"
    if link.get("healthy") is None:
        return "checking"
    return "healthy" if link["healthy"] else "failed"


def dashboard(report, width):
    rows = []

    def add(text, style="normal"):
        rows.append((style, clip(text, width)))

    checked = report.get("last_check")
    age = f"{max(0, int(time.time() - checked))}s ago" if checked else "waiting"
    mode = report["mode"] or "unmanaged"
    if report.get("manual"):
        mode += f" / {report['manual']}" + (" strict" if report["strict"] else "")
    add(f"Router  {report['service']}   |   {mode}   |   Health {age}")
    add(
        "IPv4    " + (report["path"] or "No route"),
        "ok" if report["egress"] else "warn",
    )
    if report.get("error"):
        add(report["error"], "warn")
    if report.get("decision"):
        add("Policy  " + report["decision"])
    if report.get("last_failover"):
        add("Last switch  " + report["last_failover"])

    add(" WAN   /   Internet paths", "section")
    if report["uplinks"]:
        for name, u in report["uplinks"].items():
            label = link_label(u)
            marker = (
                "*" if u["connected"] and u["interface"] == report["egress"] else " "
            )
            add(
                f"{marker} {name}  {u['interface']}  {label}  via {u.get('gateway') or '—'}"
                f"  metric {value_or_dash(u.get('metric'))}",
                {"healthy": "ok", "failed": "warn"}.get(label, "normal"),
            )
            if u.get("loss") is not None:
                add(
                    f"  RTT {value_or_dash(u.get('latency_ms'))} ms   Loss {u['loss']:.1%}"
                    f"   Jitter {value_or_dash(u.get('variation_ms'))} ms"
                    f"   Score {value_or_dash(u.get('score'))}"
                )
            if u.get("channel"):
                add(
                    f"  Ch {u['channel']}   {u.get('frequency_mhz')} MHz"
                    f"   Signal {value_or_dash(u.get('signal_dbm'))} dBm"
                )
    else:
        for route in report["defaults"]:
            dev = route.get("dev")
            add(
                f"{'*' if dev and dev == report['egress'] else ' '} {dev or route.get('type', 'unknown')}   via {route.get('gateway', '—')}   metric {route.get('metric', 0)}"
            )
        if not report["defaults"]:
            add("  No IPv4 default routes", "warn")
        add("  Live host data · waiting for Nexus health samples")

    ap = report.get("ap") or {}
    add(" LAN   /   Private Wi-Fi", "section")
    if ap:
        add(
            f"  {ap.get('ssid', '—')}  {'up' if ap.get('connected') else 'down'}"
            f"   {ap.get('interface', '—')}   {ap.get('gateway', '—')}"
            f"   Ch {ap.get('channel') or '—'}   Clients {value_or_dash(ap.get('client_count'))}"
        )
    else:
        add("  No managed AP snapshot")

    add(" TRAFFIC   /   Local interface counters", "section")
    wide = width >= 82

    def traffic_line(marker, name, rx, tx, address, received, sent):
        line = f"{marker} {name:<15.15} {rx:>10} {tx:>10}  {address:<18}"
        if wide:
            line += f" {received:>10} {sent:>10}"
        return line.rstrip()

    add(traffic_line(" ", "Interface", "RX/s", "TX/s", "IPv4", "RX total", "TX total"))
    for row in report["traffic"]:
        dev = row["device"]
        marker = "*" if dev == report["egress"] else " "
        line = traffic_line(
            marker,
            dev,
            size(row["rx"]),
            size(row["tx"]),
            row["ipv4"].splitlines()[0],
            size(row["received"]),
            size(row["sent"]),
        )
        add(line, "ok" if marker == "*" else "normal")
    if not report["traffic"]:
        add("  No network interfaces")
    return rows


def title(version, interval, paused=False):
    return f" NEXUS {version}   {'PAUSED' if paused else 'LIVE'}   {time.strftime('%H:%M:%S')}   {interval:g}s"


def interactive(screen, source, interval):
    import curses

    try:
        curses.curs_set(0)
    except curses.error:
        pass
    styles = {
        "normal": 0,
        "section": curses.A_BOLD,
        "bar": curses.A_REVERSE,
        "warn": curses.A_BOLD,
        "ok": 0,
    }
    if curses.has_colors() and "NO_COLOR" not in os.environ:
        try:
            curses.start_color()
            curses.use_default_colors()
            for index, (name, color) in enumerate(
                [
                    ("section", curses.COLOR_CYAN),
                    ("ok", curses.COLOR_GREEN),
                    ("warn", curses.COLOR_YELLOW),
                ],
                1,
            ):
                curses.init_pair(index, color, -1)
                styles[name] |= curses.color_pair(index)
        except curses.error:
            pass
    paused = False
    offset = 0
    report = source.read()
    next_update = time.monotonic() + interval
    error = ""
    while True:
        height, width = screen.getmaxyx()
        width = max(1, width - 1)
        rows = dashboard(report, width)
        if error:
            rows.insert(0, ("warn", "Refresh failed · " + error))
        visible = max(0, height - 2)
        offset = max(0, min(offset, len(rows) - visible))
        screen.erase()

        def put(y, text, style):
            try:
                screen.addstr(y, 0, clip(text, width), styles[style])
            except curses.error:
                pass  # The terminal may resize between measuring and drawing.

        put(0, title(report["version"], interval, paused).ljust(width), "bar")
        for y, (style, line) in enumerate(rows[offset : offset + visible], 1):
            put(y, line, style)
        if height > 1:
            put(
                height - 1,
                " q quit   p pause/resume   r refresh   ↑↓ scroll   * selected".ljust(
                    width
                ),
                "bar",
            )
        screen.refresh()
        screen.timeout(
            -1 if paused else max(1, int((next_update - time.monotonic()) * 1000))
        )
        key = screen.getch()
        if key in (ord("q"), ord("Q"), 27):
            return
        if key in (ord("p"), ord(" ")):
            paused = not paused
            if not paused:
                next_update = 0
        if key in (curses.KEY_UP, curses.KEY_DOWN):
            offset += 1 if key == curses.KEY_DOWN else -1
        if key == ord("r") or (not paused and time.monotonic() >= next_update):
            try:
                report = source.read()
                error = ""
            except (OSError, RuntimeError, ValueError) as exc:
                offset = 0
                error = str(exc)
            next_update = time.monotonic() + interval


def watch(interval, count=None):
    source = Traffic()
    if (
        count is not None
        or not (sys.stdin.isatty() and sys.stdout.isatty())
        or os.environ.get("TERM", "dumb") == "dumb"
    ):
        for n in range(count or 1):
            if n:
                time.sleep(interval)
            report = source.read()
            print(title(report["version"], interval))
            print("\n".join(line for _, line in dashboard(report, 120)), flush=True)
        return
    import curses

    try:
        curses.wrapper(interactive, source, interval)
    except curses.error as exc:
        raise RuntimeError("Terminal unavailable. Try nexus watch --once.") from exc
