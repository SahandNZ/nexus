"""Responsive terminal presentation for nexus router watch."""

import math
import os
import sys
import time
import unicodedata

from ..services.status import stale
from ..services.traffic import Traffic


def _cell_width(char):
    if unicodedata.category(char) in ("Mn", "Me"):
        return 0
    return (
        2
        if char.isprintable() and unicodedata.east_asian_width(char) in ("F", "W")
        else 1
    )


def clip(text, width):
    """Drop control sequences and fit text to terminal cells."""
    chars = []
    for char in text:
        if not char.isprintable():
            char = " "
        width -= _cell_width(char)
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


def cells(text):
    return sum(map(_cell_width, text))


def field(text, width):
    value = clip(str(text), width)
    return value + " " * max(0, width - cells(value))


def split_line(left, right, width, fill=" "):
    gap = width - cells(left) - cells(right)
    return left + fill * gap + right if gap >= 1 else clip(left, width)


def spark(values, width, ceiling=None, level=0, height=1):
    """Render one horizontal slice of a graph, counting levels from the bottom."""
    samples = values[-width:]
    peak = ceiling or max((n for n in samples if n), default=1)

    def block(value):
        if value is None:
            return " "
        if not value:
            return " " if level else "·"
        units = max(1, round(8 * height * value / peak)) - level * 8
        return " ▁▂▃▄▅▆▇█"[max(0, min(8, units))]

    return "".join(map(block, samples)).rjust(width)


class Frame:
    def __init__(self, width):
        self.outer = max(1, width)
        self.width = max(1, width - 4)
        self.rows: list[tuple[str, str]] = []

    def section(self, name, hint=""):
        start = "├" if self.rows else "╭"
        right = f" {hint} ──╮" if hint else "╮"
        if self.rows:
            right = right[:-1] + "┤"
        left = start + "─ " + name + " "
        if cells(left + right) >= self.outer:
            right = right[-1]
        self.rows.append(
            ("section", clip(split_line(left, right, self.outer, "─"), self.outer))
        )
        return len(right) > 1

    def line(self, text, style="normal", right=""):
        content = split_line(text, right, self.width) if right else text
        self.rows.append(
            (style, clip("│ " + field(content, self.width) + " │", self.outer))
        )

    def note(self, label, message, style="muted"):
        text = label + message
        while text:
            part = clip(text, self.width)
            if not part:
                break
            if len(part) < len(text) and " " in part.strip():
                part = part.rsplit(" ", 1)[0]
            self.line(part, style)
            text = text[len(part) :].lstrip()

    def finish(self):
        self.rows.append(
            ("section", clip("╰" + "─" * (self.outer - 2) + "╯", self.outer))
        )
        return self.rows


def meter(label, percent, width):
    value = f"{percent:.1f}%" if percent is not None else "—"
    length = width - len(label) - 10
    if length < 4:
        return split_line(label, value, width)
    filled = round(length * percent / 100) if percent is not None else 0
    bar = "█" * filled + ("░" if percent is not None else " ") * (length - filled)
    return f"{label} ▕{bar}▏ {value:>6}"


def system_panel(frame, report, details):
    cpu = report.get("cpu", {})
    cores = [(name[3:], value) for name, value in cpu.items() if name != "cpu"]
    memory = report.get("memory")
    frame.section("SYSTEM")
    cpu_info = (
        f"{len(cores)} logical CPU" + ("s" if len(cores) != 1 else "") if cores else ""
    )
    ram_info = f"{size(memory[0])} / {size(memory[1])}" if memory else ""
    space = max(len(cpu_info), len(ram_info)) + 3 if frame.width >= 48 else 0
    width = frame.width - space
    frame.line(meter("CPU", cpu.get("cpu"), width), "ok", cpu_info if space else "")
    used = 100 * memory[0] / memory[1] if memory else None
    frame.line(meter("RAM", used, width), "rx", ram_info if space else "")
    if details and cores and frame.width >= 22:
        columns = min(len(cores), 4, max(1, frame.width // 26))
        cell = (frame.width + 3) // columns - 3
        for start in range(0, len(cores), columns):
            group = cores[start : start + columns]
            frame.line(
                "   ".join(meter(f"{i:>2}", v, cell) for i, v in group), "strong"
            )


def overview(frame, report, details):
    checked = report.get("last_check")
    age = f"{max(0, int(time.time() - checked))}s ago" if checked else "waiting"
    mode = report["mode"] or "unmanaged"
    if report.get("manual"):
        mode += f" / {report['manual']}" + (" strict" if report["strict"] else "")
    dev = report["egress"]
    profile = next(
        (r.get("profile") for r in report["links"] if r["device"] == dev), None
    )
    summary = f"{report['service']}  ·  {mode}  ·  Health {age}"
    if not frame.section("ROUTER", summary):
        frame.note("", summary)
    if stale(report):
        frame.note(
            "STALE  ",
            "Check the system clock and nexus-router.service logs.",
            "warn",
        )
    path = report["path"].split()
    route = f"* {dev}" if dev else "No IPv4 route"
    if profile:
        route += "  /  " + profile
    if "via" in path[:-1]:
        route += "  →  " + path[path.index("via") + 1]
    frame.line(route, "strong" if dev else "warn", "IPv4")
    if details:
        frame.note("Route   ", report["path"] or "—")
    if report.get("error"):
        frame.note("Error   ", report["error"], "warn")
    decision = report.get("decision")
    if decision:
        warning = "suspended" in decision
        if details or warning:
            frame.note("Policy  ", decision, "warn" if warning else "muted")
    last = report.get("last_failover")
    if details and last and last != decision:
        frame.note("Last switch  ", last)
    history = report.get("history", [])
    if history and frame.width >= 30:
        for i, (label, style) in enumerate([("↓ RX", "rx"), ("↑ TX", "tx")]):
            values = [sample[i] for sample in history]
            rate = size(values[-1]) + "/s" if values[-1] is not None else "sampling"
            prefix = f"{label} {rate:>13}  "
            show_peak = frame.width >= 64
            width = frame.width - len(prefix) - 2 - (19 if show_peak else 0)
            peak = max((v for v in values[-width:] if v is not None), default=None)
            high = (
                f"  peak {size(peak):>10}/s" if show_peak and peak is not None else ""
            )
            frame.line(prefix + "▕" + spark(values, width) + "▏" + high, style)


def latency_scale(report, width):
    """Keep RTT comparable across WANs, even with a single sample."""
    peak = max(
        (
            max(sample.rtt or 0, sample.jitter or 0)
            for series in report.get("quality", {}).values()
            for sample in series[-width:]
        ),
        default=0,
    )
    return max(100, math.ceil(peak / 50) * 50)


def graphs(frame, report):
    """Two rows per metric fit a route and two WANs on a 24-line terminal."""
    width = frame.width - 22

    def graph(label, values, style, ceiling, scale):
        for level, caption in [(1, label), (0, scale)]:
            bars = spark(values, width, ceiling, level, 2)
            frame.line(field(caption, 19) + " ▕" + bars + "▏", style)

    history = report.get("history", [])
    frame.section("TRAFFIC", (report["egress"] or "No route") + "  ·  bytes/s")
    for i, (name, style) in enumerate([("↓ RX", "rx"), ("↑ TX", "tx")]):
        values = [pair[i] for pair in history[-width:]]
        peak = max((n for n in values if n is not None), default=None)
        current = values[-1] if values else None
        graph(name + "  " + size(current), values, style, peak, "peak  " + size(peak))
    scale = latency_scale(report, width)
    outdated = stale(report)
    for name, u in report["uplinks"].items():
        frame.section(
            "WAN  /  " + name,
            u["interface"] + "  ·  " + ("STALE" if outdated else link_label(u).upper()),
        )
        samples = report.get("quality", {}).get(name, [])
        latency = u.get("latency_ms")
        loss = u.get("loss")
        graph(
            "RTT   " + (f"{latency} ms" if latency is not None else "—"),
            [s.rtt for s in samples],
            "rx",
            scale,
            f"0–{scale} ms",
        )
        graph(
            "Loss  " + (f"{loss:.1%}" if loss is not None else "—"),
            [s.loss for s in samples],
            "bad" if loss else "ok",
            1,
            "0–100%",
        )
        jitter = u.get("variation_ms")
        label = "Jitter  " + (f"{jitter} ms" if jitter is not None else "—")
        frame.line(
            field(label, 19)
            + " ▕"
            + spark([s.jitter for s in samples], width, scale)
            + "▏",
            "tx",
        )
        signal = u.get("signal_dbm")
        if signal is not None or any(s.signal is not None for s in samples):
            label = "Signal  " + (f"{signal} dBm" if signal is not None else "—")
            levels = [
                max(0, 100 + s.signal) if s.signal is not None else None
                for s in samples
            ]
            frame.line(field(label, 19) + " ▕" + spark(levels, width, 70) + "▏", "ok")
    frame.line("Newest samples on the right  ·  Dots mark zero", "muted")


def signal_meter(signal):
    if signal is None:
        return "—"
    bars = max(1, min(5, (signal + 100) // 10))
    return "▰" * bars + "▱" * (5 - bars) + f" {signal} dBm"


def wan(frame, report, details):
    links = report["uplinks"]
    frame.section("WAN", "Internet paths")
    width = (frame.width - 19) // 2
    scale = latency_scale(report, max(1, width))
    outdated = stale(report)
    for name, u in links.items():
        dev = u["interface"]
        selected = u["connected"] and dev == report["egress"]
        label = "stale" if outdated else link_label(u)
        style = {
            "stale": "warn",
            "healthy": "ok",
            "failed": "bad",
            "offline": "warn",
        }.get(label, "normal")
        marker = "*" if selected else " "
        signal = u.get("signal_dbm")
        radio = ""
        if signal is not None:
            radio = signal_meter(signal)
        if u.get("channel"):
            radio += f"  Ch {u['channel']}"
        if frame.width >= 59 and cells(name) <= 12 and cells(dev) <= 10:
            head = f"{marker} {field(name, 12)} {field(dev, 10)} {label.upper():<8}"
            if u.get("metered") and frame.width >= 68:
                head += "  metered"
        else:
            head = f"{marker} {name}  {label.upper()}"
        if cells(head + radio) >= frame.width and radio:
            frame.note("", head, style)
            frame.line("  " + radio)
        else:
            frame.line(head, style, radio)
        if u.get("loss") is not None:
            rtt = f"RTT {value_or_dash(u.get('latency_ms'))} ms"
            loss = f"Loss {u['loss']:.1%}"
            jitter = f"Jitter {value_or_dash(u.get('variation_ms'))} ms"
            stats = f"{rtt:<16}{loss:<14}{jitter}"
            score = "Score " + str(value_or_dash(u.get("score")))
            if len(stats + score) + 3 > frame.width:
                frame.note("  ", rtt + "   " + loss)
                frame.line("  " + jitter, "muted", score)
            else:
                frame.line("  " + stats, "muted", score)
            samples = report.get("quality", {}).get(name, [])
            if samples and frame.width >= 44:
                rtt_chart = spark([s.rtt for s in samples], width, scale)
                loss_chart = spark([s.loss for s in samples], width, 1)
                frame.line(
                    f"  RTT ▕{rtt_chart}▏   Loss ▕{loss_chart}▏",
                    "bad" if u["loss"] else "rx",
                )
        if details:
            meta = [
                dev,
                "via " + (u.get("gateway") or "—"),
                "metric " + str(value_or_dash(u.get("metric"))),
            ]
            if u.get("frequency_mhz"):
                meta.append(f"{u['frequency_mhz']} MHz")
            if u.get("metered"):
                meta.append("metered")
            frame.note("  ", "  ·  ".join(meta))
    if not links:
        for route in report["defaults"]:
            dev = route.get("dev")
            marker = "*" if dev and dev == report["egress"] else " "
            frame.line(
                f"{marker} {dev or route.get('type', 'unknown')}   via {route.get('gateway', '—')}   metric {route.get('metric', 0)}"
            )
        if not report["defaults"]:
            frame.line("No IPv4 default routes", "warn")
        frame.line("Host only  ·  No Nexus health samples", "muted")


def table(columns, width):
    """Positive sizes align left, negative sizes right. Share extra cells between columns."""
    used = sum(abs(n) for _, n in columns)
    gaps = max(1, len(columns) - 1)
    room = max(gaps, min(width, 148) - used)
    result = []
    for i, (text, n) in enumerate(columns):
        if i:
            result.append(" " * (i * room // gaps - (i - 1) * room // gaps))
        result.append(field(text, n) if n > 0 else str(text).rjust(-n))
    return "".join(result)


def client_list(frame, report, expanded, *, standalone=False):
    rows = report.get("clients")
    ap = report.get("ap") or {}
    if standalone:
        frame.section("CLIENTS", "Wi-Fi  ·  " + ap.get("ssid", "—"))
    if rows is None:
        frame.line(
            "Station list unavailable" if ap.get("connected") else "No active Nexus AP",
            "warn",
        )
        return
    if not rows:
        frame.line("No Wi-Fi clients connected")
        return

    def table_line(identity, ip, signal, down, up, duration, received, sent, style):
        columns = [(identity, 8), (ip, 15)]
        if frame.width >= 39:
            columns.append((signal, 13))
        if frame.width >= 65:
            columns.extend([(down, -12), (up, -12)])
        if frame.width >= 75:
            columns.append((duration, -9))
        if frame.width >= 97:
            columns.extend([(received, -10), (sent, -10)])
        text = table(columns, frame.width)
        frame.line(text, style)

    table_line(
        "CLIENTS",
        "IPv4",
        "Signal",
        "↓ Download",
        "↑ Upload",
        "Connected",
        "↓ Total",
        "↑ Total",
        "bar",
    )
    for client in rows:
        ip = client["ipv4"] or "—"
        signal = signal_meter(client["signal"])
        down, up = (
            size(client[key]) + "/s" if client[key] is not None else "—"
            for key in ("down", "up")
        )
        seconds = client["seconds"]
        duration = (
            "—"
            if seconds is None
            else f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}"
        )
        received, sent = size(client.get("down_total")), size(client.get("up_total"))
        table_line(
            client["id"], ip, signal, down, up, duration, received, sent, "normal"
        )
        if expanded and frame.width < 97:
            if frame.width < 39:
                frame.line("Signal  " + signal)
            if frame.width < 65:
                frame.line(f"↓ {down}   ↑ {up}", "rx")
            prefix = f"Connected {duration}   " if frame.width < 75 else ""
            frame.note("", prefix + f"Total ↓ {received}   ↑ {sent}")


def lan(frame, report, details):
    ap = report["ap"]
    up = ap.get("connected")
    rows = report.get("clients")
    clients = "Clients " + str(
        len(rows) if rows is not None else value_or_dash(ap.get("client_count"))
    )
    info = f"{'UP' if up else 'DOWN'}   {ap.get('ssid', '—')}   {ap.get('interface', '—')}   {ap.get('gateway', '—')}   Ch {ap.get('channel') or '—'}"
    if not details and up and cells(info + clients) + 20 < frame.outer:
        frame.section("LAN / AP", info + "   " + clients)
    elif cells(info + clients) >= frame.width:
        frame.section("LAN / AP")
        frame.line(clients, "strong")
        frame.note("", info, "ok" if up else "warn")
    else:
        frame.section("LAN / AP")
        frame.line(info, "ok" if up else "warn", clients)
    client_list(frame, report, details)


def interfaces(frame, report):
    frame.section("TRAFFIC", "Local interface counters")
    totals = frame.width >= 75
    address = frame.width >= 55
    meter_width = min(10, (frame.width - 83) // 2) if frame.width >= 99 else 0
    peak = max(
        (row[key] or 0 for row in report["traffic"] for key in ("rx", "tx")), default=0
    )

    def rate(value):
        if not meter_width:
            return size(value)
        count = max(1, round(meter_width * value / peak)) if value else 0
        meter = (
            "█" * count + "░" * (meter_width - count)
            if value is not None
            else " " * meter_width
        )
        return f"{size(value):>10} {meter}"

    rate_width = 10 + (meter_width + 1 if meter_width else 0)
    reserved = 4 + 2 * rate_width + (20 if address else 0) + (22 if totals else 0)
    longest = max([9] + [cells(row["device"]) for row in report["traffic"]])
    name_width = min(15, longest, max(5, frame.width - reserved))
    profile_width = min(26, max(0, frame.width - reserved - name_width - 2))
    profiles = {link["device"]: link.get("profile") or "—" for link in report["links"]}

    def line(marker, dev, rx, tx, ip, received, sent, style, profile):
        columns = [(f"{marker} {dev}", name_width + 2)]
        if profile_width >= 10:
            columns.append((profile, profile_width))
        columns.extend([(rx, -rate_width), (tx, -rate_width)])
        if address:
            columns.append((ip, 18))
        if totals:
            columns.extend([(received, -10), (sent, -10)])
        frame.line(table(columns, frame.width), style)

    # Keep the headers over the numbers, leaving the meter cells blank.
    spacer = " " * (meter_width + 1) if meter_width else ""
    line(
        " ",
        "Interface",
        "RX/s" + spacer,
        "TX/s" + spacer,
        "IPv4",
        "RX total",
        "TX total",
        "muted",
        "Profile",
    )
    for row in report["traffic"]:
        dev = row["device"]
        active = dev == report["egress"]
        line(
            "*" if active else " ",
            dev,
            rate(row["rx"]),
            rate(row["tx"]),
            row["ipv4"].splitlines()[0],
            size(row["received"]),
            size(row["sent"]),
            "strong" if active else "normal",
            profiles.get(dev, "—"),
        )
    if not report["traffic"]:
        frame.line("No network interfaces", "muted")


def dashboard(report, width, details=True, charts=False, clients=False):
    frame = Frame(width)
    if clients:
        client_list(frame, report, True, standalone=True)
        return frame.finish()
    if charts and frame.width >= 30:
        graphs(frame, report)
        return frame.finish()
    system_panel(frame, report, details)
    overview(frame, report, details)
    interfaces(frame, report)
    wan(frame, report, details)
    if report.get("ap"):
        lan(frame, report, details)
    else:
        frame.line("No managed AP snapshot", "muted")
    return frame.finish()


def title(version, interval, paused=False):
    return f" NEXUS {version}   {'PAUSED' if paused else 'LIVE'}   {time.strftime('%H:%M:%S')}   {interval:g}s"


def viewport(rows, visible, offset):
    """Scroll only the client rows if the fixed area leaves room for a device."""
    offset = max(0, min(offset, len(rows) - visible))
    for i, (style, _) in enumerate(rows):
        if style == "bar" and i + 2 < visible < len(rows):
            start = i + 1
            count = visible - start - 1
            return (
                rows[:start]
                + rows[start + offset : start + offset + count]
                + rows[-1:],
                offset,
                count,
                len(rows) - start - 1,
            )
    return rows[offset : offset + visible], offset, visible, len(rows)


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
        "strong": curses.A_BOLD,
        "muted": 0,
        "rx": curses.A_BOLD,
        "tx": curses.A_BOLD,
        "bad": curses.A_BOLD,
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
                    ("rx", curses.COLOR_CYAN),
                    ("tx", curses.COLOR_MAGENTA),
                    ("bad", curses.COLOR_RED),
                    ("strong", curses.COLOR_GREEN),
                ],
                1,
            ):
                curses.init_pair(index, color, -1)
                styles[name] |= curses.color_pair(index)
        except curses.error:
            pass
    paused = False
    details = False
    charts = False
    clients = False
    offset = 0
    report = source.read()
    next_update = time.monotonic() + interval
    error = ""
    while True:
        height, width = screen.getmaxyx()
        left = max(0, (width - 150) // 2)
        width = min(150, max(1, width - 1))
        rows = dashboard(report, width, details, charts, clients)
        if error:
            rows.insert(0, ("warn", "Refresh failed · " + error))
        visible = max(0, height - 2)
        page, offset, page_size, total = viewport(rows, visible, offset)
        screen.erase()

        def put(y, text, style):
            try:
                if text.startswith("│") and text.endswith("│") and width >= 5:
                    screen.addstr(y, left, "│", styles["section"])
                    screen.addstr(y, left + 1, text[1:-1], styles[style])
                    screen.addstr(y, left + width - 1, "│", styles["section"])
                else:
                    screen.addstr(y, left, clip(text, width), styles[style])
            except curses.error:
                pass  # The terminal may resize between measuring and drawing.

        heading = title(report["version"], interval, paused)
        put(0, split_line(heading, "NETWORK MONITOR  ", width).ljust(width), "bar")
        for y, (style, line) in enumerate(page, 1):
            put(y, line, style)
        if height > 1:
            keys = " q quit  p " + ("resume" if paused else "pause")
            keys += "  c " + ("back" if clients else "clients")
            keys += "  g " + ("back" if charts else "graphs")
            keys += (
                "  d "
                + ("summary" if details and not charts and not clients else "details")
                + "  r refresh"
            )
            scroll = (
                f"↑↓ {offset + 1}–{offset + page_size}/{total} "
                if page_size < total
                else "* current route "
            )
            put(height - 1, split_line(keys, scroll, width).ljust(width), "bar")
        screen.refresh()
        screen.timeout(
            -1 if paused else max(1, int((next_update - time.monotonic()) * 1000))
        )
        key = screen.getch()
        if key in (ord("q"), ord("Q"), 27):
            return
        if key == ord("d"):
            details = charts or clients or not details
            charts = False
            clients = False
            offset = 0
        if key == ord("c"):
            clients = not clients
            charts = False
            offset = 0
        if key == ord("g"):
            charts = not charts
            clients = False
            offset = 0
        if key in (curses.KEY_PPAGE, curses.KEY_NPAGE):
            offset += page_size if key == curses.KEY_NPAGE else -page_size
        if key in (curses.KEY_HOME, curses.KEY_END):
            offset = 0 if key == curses.KEY_HOME else len(rows)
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
        raise RuntimeError(
            "Terminal unavailable. Try nexus router watch --once."
        ) from exc
