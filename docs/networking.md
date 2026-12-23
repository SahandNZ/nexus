# Operating WAN, LAN and Wi-Fi

[Documentation](README.md) · [Command reference](commands.md) · [Settings](configuration.md)

Nexus separates the internet connection, the private IP network and the wireless access point. Start with `nexus router status` for an overview, then inspect the relevant group. The WAN, LAN and Wi-Fi examples assume the [system CLI and router service](installation.md) are installed.

## Live dashboard

Run `nexus router watch` in a terminal for a read-only view, including over SSH. Before router setup you can already see IPv4 routes and traffic. Once the service publishes health samples you also see the routing mode, last decision, WAN quality, radio signal, private gateway and associated client count.

| Key | Action |
| --- | --- |
| `c` | Show all associated Wi-Fi clients or return to the dashboard |
| `g` | Toggle expanded traffic, RTT, loss, jitter and signal graphs |
| `d` | Toggle per-CPU meters, full route, policy, last switch, gateway, metric and radio frequency |
| `p` or space | Pause or resume the display. The service keeps running. |
| `r` | Refresh once, even while paused |
| ↑ / ↓ | Scroll in a short terminal |
| Page Up / Page Down | Move one screen |
| Home / End | Jump to the top or bottom |
| `q` or Esc | Exit and restore the terminal |

**System.** The first two meters show total CPU utilization between samples and RAM in use. Nexus reads Linux `/proc/stat` and `/proc/meminfo` locally. Idle and I/O wait time are excluded from busy time. Used memory is total minus available, so reclaimable cache does not count as fully occupied. A dash means the counters are unavailable or a new sample is needed. Press `d` for one meter per logical CPU. Narrow terminals retain the percentages. No additional service or package is needed.

**Route and WAN health.** The star marks the interface in the current IPv4 route lookup. The router panel shows its live NetworkManager profile. The WAN panel uses the latest service sample. If the interface is carrying traffic while `home` is offline, check the sample age and compare the active profile with the one registered during setup. A different profile on the same interface can suspend automatic route selection. Press `d` for the policy and default route metrics.

**Reading the charts.** RX and TX show bytes per second averaged between local readings on the selected interface. Each refresh adds a column at the right. Each direction scales independently to its own visible peak. A dot means zero traffic and a blank means no sample. The first reading and counter resets need another sample before a rate is available. The charts keep up to 96 readings in memory and reset when the route moves to another interface.

**Comparing WANs.** Press `g` to expand the graphs, then press it again to return. RTT and jitter share a vertical scale across WANs, starting at 0 and extending to at least 100 ms. Packet loss always uses 0–100%. Signal bars grow taller as reception improves, from −100 to −30 dBm. Each new service timestamp adds one observation of the rolling health metrics. Changing the display interval won't generate extra pings. The graphs start empty each time you launch the monitor.

**Wi-Fi clients.** The CLIENTS table sits under LAN / AP, after TRAFFIC and WAN, and lists one station per row. Use the arrow keys to scroll. The charts and column headings stay in place when space permits. Press `c` to focus on the list and see totals even on smaller screens. Each row starts with the last three MAC bytes and the IPv4 address from the local neighbor cache when known. A station can appear before its address is known. Only stations reported by `iw` appear. A stale neighbor entry alone cannot add a client.

The arrows show traffic from each client's perspective. ↓ measures bytes sent to the client and ↑ measures bytes received from it. Rates need two samples. Connection time and totals come from the Wi-Fi driver. A dash marks unavailable data. If station access is restricted, the overview retains the service's client count. Plain snapshots include the full list when available. Redact client details before sharing output.

**Interface totals.** A wider terminal adds IPv4 addresses, cumulative byte counts and NetworkManager profile names as space allows. In wide terminals, the longest RX or TX bar represents the highest current rate across all interfaces. When NetworkManager reports a new profile name on the same device, Nexus starts a new rate sample and clears the affected active chart. These counters include local traffic and can count the same forwarded packets on multiple interfaces. They measure actual use, not available bandwidth.

The default refresh interval is two seconds. Use `-n` or `--interval` with 0.5 to 300 seconds. This changes only the display. WAN health is marked `STALE` after 90 seconds or two configured monitoring intervals, whichever is longer. Older service snapshots that omit the interval use 90 seconds. Future timestamps also count as stale. Check the service logs and system clock before relying on stale readings. Watching sends no additional probes. A routing change over SSH requires a direct connection through an active AP with a fresh health report. If that check fails, use a local console.

```bash
nexus router watch -n 1
nexus router watch --once
nexus router watch --count 3 --interval 2
```

Without an interactive terminal the command prints one plain snapshot by default. Use `--count` to capture several, or `nexus router status --json` for automation. Set `NO_COLOR=1` to disable terminal colors.

## WAN

A WAN profile represents an internet source. The primary NetworkManager Wi-Fi profile is called `home`. The optional phone supplied during installation is called `mobile`.

```bash
nexus router wan list
nexus router wan status --json
```

| Field | How to interpret it |
| --- | --- |
| `saved` | Nexus remembers the profile across reboots. |
| `enabled` | The policy may use this profile. |
| `available` | A station can see the SSID on a supported channel, or the connection is up. Channel and device checks still apply. |
| `connected` | NetworkManager reports the expected profile UUID on its interface. |
| `healthy` | At least one configured internet target replied in the latest round. A null value means there is no current measurement. |
| `active` | The effective route to the first target uses this interface. A selected path can still be unhealthy. |

### Add an internet connection

Use `nexus router wan add` for interactive setup. The wizard asks about the connection type, device, priority, enabled state and metering. A new Wi-Fi profile also needs an SSID and a privately entered password.

```bash
nexus router wan add --name travel --ssid "Travel WiFi" --metered
nexus router wan priority travel 200
nexus router wan test travel
```

The default `auto` interface uses the secondary station. Multiple saved profiles can share it, with only one active at a time. For a separate radio, pass its interface with `--interface`. A test can temporarily activate an idle device. It will refuse to evict a different profile.

If a NetworkManager Ethernet profile is already connected, register it using its actual interface name. Replace the example device before running this command.

```bash
nexus router wan add --name wired --type ethernet --interface enp3s0 --priority 50
```

NetworkManager retains ownership of the primary and external Ethernet profiles. Disabling a profile excludes it from Nexus decisions. NetworkManager can keep an external profile connected and keep its routes.

### Manual selection

```bash
nexus router wan switch travel --dry-run
nexus router wan switch travel --no-strict
nexus router wan status
```

The preview checks station ownership, radio compatibility and current strict-mode metric conflicts without activating a station or sending probes. The actual switch can replace a managed station already using the selected interface. It checks the IPv4 address, dynamic gateway and interface-bound probes, then verifies the effective route to each probe target. On failure it attempts to restore the previous connection and owned route. Keep console access available. When an edit reconnects a WAN with a Nexus-managed preferred route, Nexus rechecks the new DHCP gateway and restores the preference before saving. An interruption during reconnection is still possible.

Manual selection persists. During an outage, the requested name in `manual` can differ from the actual path in `active`. Nexus normally falls back to a working link and tries to return to the requested one.

To keep the phone as a backup, run `nexus router wan switch home --no-strict` after setup. The service prefers home while it works and can fall back to a healthy phone. Health probes still use some mobile data. In automatic mode a higher-quality mobile link can win even while home is online.

```bash
nexus router wan switch travel --strict
nexus router wan switch home --no-strict
nexus router wan auto
```

Strict mode requests an unreachable main-table IPv4 default when the selected link has no replies. This can interrupt internet access. It cannot guarantee traffic isolation. IPv6, more specific routes, policy tables, other managers and the interval between checks can bypass it. Omitting both flags retains the stored strict preference. Automatic selection ignores that preference.

### Automatic selection

```bash
nexus router wan auto
nexus router wan priority home 100
nexus router config get routing.switch_threshold
nexus router logs -f
```

The default policy checks each enabled connection about every five seconds. One missed public target need not trigger a switch. Confirmed loss normally requires two fully missed rounds. With enough samples, a challenger can win by improving the quality score by 20%. Lower priority numbers help break close decisions. See the [score calculation](architecture.md#health-and-policy).

Metered Wi-Fi can carry both probes and user traffic. To make a metered connection less attractive while other links are healthy, set a positive `routing.metered_penalty`. Disable a managed profile to keep Nexus from selecting it.

### Maintain saved profiles

```bash
nexus router wan edit travel --rotate
nexus router wan disable travel
nexus router wan enable travel
nexus router wan remove travel --dry-run
```

Return to automatic selection before disabling or removing the pinned connection. A password or interface change can reconnect a managed station. Removing `home` requires uninstalling the router because that profile anchors the radio configuration.

## LAN

The private LAN currently uses the Nexus Wi-Fi interface. A connected Ethernet WAN remains a separate network. The LAN commands restrict observations to the configured private interface and subnet.

```bash
nexus router lan status
nexus router lan clients --json
nexus router lan dhcp --json
```

Check `profile_active` to confirm the expected NetworkManager profile is active. Check `gateway_assigned` to see whether both the gateway address and prefix match that interface. The two configuration flags for DHCP and DNS forwarding reflect the profile's shared IPv4 method. Verify the services from a client before relying on them.

### Three views of a client

| Command | Data source | What an entry means |
| --- | --- | --- |
| `nexus router ap clients` | Station list from `iw` | A Wi-Fi station is associated. It may still be waiting for an address. |
| `nexus router lan dhcp` | NetworkManager's interface-specific dnsmasq lease file | An IPv4 lease has not expired. A device can leave before its lease expires. |
| `nexus router lan clients` | Kernel IPv4 neighbor cache | The router has resolved an IP address to a MAC address. A `STALE` entry may remain after disconnect. |

For example, if a laptop is listed by Wi-Fi alone, renew its DHCP lease and check the LAN gateway. If a device uses a static address, it can appear in the neighbor cache without a lease. Generate traffic to the gateway before interpreting an empty cache.

The DHCP report looks for `/var/lib/NetworkManager/dnsmasq-INTERFACE.leases` while the shared profile and gateway are active. An empty list with `leases_available: true` means no valid leases were found in that file. A false flag means lease observations were unavailable, for example because the distribution uses a different path. Nexus ignores malformed, expired and out-of-subnet entries. Client identifiers from the lease file are omitted.

### Change the gateway

Choose a private subnet that does not overlap upstream, Docker or VPN routes. This example uses a gateway address with a prefix. Run it from a local console.

```bash
nexus router lan gateway 10.79.0.1/24 --dry-run
nexus router lan gateway 10.79.0.1/24
nexus router lan status
```

Nexus validates the address against main-table routes and updates the shared profile. An active AP restarts. Rejoin clients or renew their leases, then use the new gateway address for local access. The Wi-Fi password stays unchanged. With the service stopped, the new gateway takes effect on startup.

## Wi-Fi

The `ap` group controls the private access point. Use the `wan` group for upstream Wi-Fi profiles.

```bash
nexus router ap status
nexus router ap clients
nexus router ap password reset --dry-run
nexus router ap password reset
```

Enter the new password twice at the hidden prompts. A mismatch leaves the profile unchanged. To display the saved password, run `nexus router ap password show` in a private terminal. Redirection and pipes are refused. An older profile containing only a derived key needs one reset before display is possible. Reconnect clients using the new credential after the AP restarts. Change the visible network name with `nexus router config set ap.ssid "Lab WiFi"`. This also requires a new passphrase. The AP uses WPA2-Personal, RSN and CCMP.

```bash
nexus router ap restart --dry-run
nexus router ap disable --dry-run
nexus router ap enable --dry-run
```

A restart drops wireless clients temporarily. Disabling Wi-Fi persists across reboots and takes down the current private LAN. Enabling it starts the AP when the service runs. Use the local console if Wi-Fi is your management path.

### Radio planning

On one physical radio, Nexus keeps the stations and AP on a common supported channel. The supported choices are 1–13 and 36, 40, 44 and 48, subject to the driver and local regulatory rules. A network may be visible on a different channel and still be incompatible. Use another adapter or align the upstream channels.

With automatic synchronization enabled, the AP follows an active station. If no upstream connects, Nexus can keep the current AP channel or use the fallback. The default discovery interval is 30 seconds. Review the [P2P migration notes](migration.md) before allowing Nexus to release idle Wi-Fi Direct resources.
