# Settings

[Documentation](README.md) · [Command reference](commands.md#config) · [Operator walkthrough](networking.md)

The root-only directory `/etc/nexus-router/` keeps configuration and migration metadata together in a single atomically replaced `state.json` (version 2). The [example](config.example.json) illustrates the config section using synthetic profile IDs. The installer creates real IDs. Manage settings through the CLI to keep the keyfiles and live service consistent.

```bash
nexus router config validate
nexus router config show
nexus router config get uplinks.home.priority
nexus router config set monitoring.interval 10 --dry-run
nexus router config set monitoring.interval 10
nexus router config set monitoring.targets '["1.1.1.1","8.8.8.8"]'
nexus router config set routing.switch_threshold 0.20
nexus router config set routing.mode auto
```

Strings are plain arguments. Numbers, booleans and lists use JSON. The service reloads settings under the same directory lock as CLI changes. The daemon can continue to access state while a profile edit waits for a password. Concurrent changes cause a retry error if the previous snapshot is stale.

| Key | Meaning |
| --- | --- |
| `monitoring.interval` | Probe interval in seconds, 1–300, default 5 |
| `monitoring.discovery_interval` | Time between station and AP recovery attempts, 5–3600 seconds, default 30 |
| `monitoring.window` | Approximate observation span in seconds, 1–3600, default 30 |
| `monitoring.failures` | Consecutive completely missed rounds for confirmed loss, 2–10, default 2 |
| `monitoring.targets` | Two to six distinct off-link IPv4 addresses that should reply to ICMP. WAN neighbors, the enabled AP subnet and non-routable addresses cannot establish internet health. Skipped targets count as missed samples. |
| `routing.mode` | Use `auto` or select manual mode via `nexus router wan switch NAME` |
| `routing.strict` | Request no fallback for a manual pin, default false |
| `routing.switch_threshold` | Fractional improvement required, greater than 0 and less than 1, default 0.20 |
| `routing.metered_penalty` | Extra quality score for metered links, 0–10000, default 0 |
| `ap.ssid` | Visible private network name. A change prompts for a fresh passphrase. |
| `ap.gateway` | Gateway and IPv4 prefix (/8 to /30), checked for route overlap. Equivalent dotted masks are normalized to prefix lengths. |
| `ap.enabled` | Start the shared AP with the service, default true |
| `ap.sync` | Follow a primary-radio station channel when present, default true. When false, the enabled AP reserves its channel even during offline startup. |
| `ap.channel` | Fallback or fixed channel. Supported values are 1–13, 36, 40, 44 and 48. |
| `release_p2p` | Allow narrowly scoped idle P2P release, default false |
| `log_level` | DEBUG, INFO, WARNING or ERROR |

The AP uses NetworkManager shared IPv4 and WPA2-Personal/RSN with CCMP. These security and DHCP settings are fixed. Interface names for the primary, AP and virtual station are installation options. Use the [WAN commands](commands.md#wan) for profile changes. Labels are 1–32 alphanumeric, underscore or hyphen characters starting with a letter or digit. SSIDs have a 32-byte limit and cannot contain a semicolon, backslash or surrounding whitespace.

## How CLI groups map to settings

CLI groups describe user tasks. The version 2 file still uses the existing profile fields, so an upgrade does not require renaming keys.

| Task | Command | Stored setting |
| --- | --- | --- |
| Change an internet profile's priority | `nexus router wan priority home 100` | `uplinks.home.priority` |
| Inspect a saved gateway | `nexus router config get ap.gateway` | `ap.gateway` |
| Preview a LAN address change | `nexus router lan gateway 10.79.0.1/24 --dry-run` | `ap.gateway` when applied |
| Enable the private access point | `nexus router ap enable` | `ap.enabled` |
| Change the private network name | `nexus router config set ap.ssid "Lab WiFi"` | `ap.ssid` and a new passphrase in the protected NetworkManager profile |

Reapplying the same SSID, channel or gateway leaves credentials and clients alone. Changing the LAN gateway or private SSID can restart the AP. Plan those changes from a local console. The shared profile provides DHCP and DNS forwarding. The CLI currently exposes their configuration and observed leases without changing independent DHCP pools or DNS upstreams.

Keep configuration exports private. They exclude key material but include network names and UUIDs.

## Optional VPN

See the [VPN settings and ownership rules](vpn.md#settings). Use `nexus router config get vpn` to inspect intent and `nexus vpn status` for live observations. Disable owned advertisements before changing the LAN.
