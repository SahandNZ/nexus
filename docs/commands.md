# Nexus CLI reference

[Documentation](README.md) · [Operator walkthrough](networking.md) · [Settings](configuration.md) · [Migration](migration.md)

Use `nexus --help` for the top level, `nexus router wan --help` for a group, and `nexus router wan switch --help` for an individual command. Options for a command go after its name. Use `-v` or `--verbose` at the top level or after the final command to send diagnostics to stderr.

| Group | Purpose |
| --- | --- |
| [System](#system) | Dashboard, diagnostics and CLI maintenance |
| [Router](#router) | Installation, service control, diagnostics and logs |
| [WAN](#wan) | Saved internet profiles, tests and route selection |
| [LAN](#lan) | Gateway, subnet, IPv4 neighbors and DHCP |
| [Wi-Fi](#wi-fi) | Private wireless access point and associated stations |
| [VPN](#vpn) | Optional remote access |
| [Config](#config) | Persistent settings and validation |

The system CLI requests sudo when required. Run disruptive operations from a local console. A preview validates the checks available before the change. Successful association, authentication and forwarding still require live verification.

## System

Run `nexus` to open the menu, or `nexus router`, `nexus vpn` or `nexus system` for a module. Without an interactive terminal, bare `nexus` prints help. Use explicit commands in scripts. Old root commands remain hidden aliases, including `nexus install` for `nexus router setup` and `nexus wan list` for `nexus router wan list`.

| Invocation | Effect |
| --- | --- |
| `nexus system status [--json]` | Summarize host, router and VPN state |
| `nexus system doctor` | Check local dependencies and configured services, VPN only in WSL |
| `nexus system version` | Show the CLI version |
| `nexus system backup` | Save the installed executable to /var/backups/nexus/cli. Confirm before replacing it |
| `nexus system update` | Confirm UPDATE to install the archive pinned by the main installer over HTTPS after checksum verification |
| `nexus system restore` | Confirm RESTORE to replace the executable with the local backup |
| `nexus system uninstall` | Confirm UNINSTALL after removing managed services to remove only the CLI |

Maintenance targets the bootstrapped CLI. Use `--dry-run` to preview. Updates trust the GitHub repository and HTTPS. Back up before upgrading. Backup and restore exclude settings, network profiles and credentials. Active services are not restarted. A saved CLI backup remains after uninstall.

## Router

| Invocation | Effect |
| --- | --- |
| `nexus router status [--json]` | Show version, systemd status, boot state, links, route lookup and the last daemon snapshot. |
| `nexus router watch [-n SECONDS] [--once or --count N]` | Follow CPU and memory use, the current IPv4 path, interface traffic, router health and Wi-Fi clients. Runs without sudo. See [dashboard controls](networking.md#live-dashboard). |
| `nexus router doctor` | Report dependencies, radio devices and advertised combinations. Missing tools yield exit 1. |
| `nexus router setup [--dry-run]` | Check prerequisites and provision the router. Confirm with `INSTALL` for real changes. |
| `nexus router start [--dry-run]` | Start the installed service. |
| `nexus router stop [--dry-run]` | Stop the service and clean up owned preferences, the AP and managed stations. Boot enablement stays unchanged. |
| `nexus router restart [--dry-run]` | Stop and start the service, temporarily dropping clients. |
| `nexus router logs [-f]` | Show the last 50 journal entries. Use `-f` or `--follow` to stream new ones. Journal access may require sudo. |
| `nexus router uninstall [--dry-run]` | Remove managed profiles and restore recorded legacy state. Confirm with `REMOVE`. Cancelling returns exit code 1 and leaves the installation intact. |

### Installation options

| Option | Meaning |
| --- | --- |
| `--primary DEVICE` | Choose the connected Wi-Fi station when discovery is ambiguous. |
| `--primary-name LABEL` | Set the local name of the selected profile. The upstream SSID stays unchanged. |
| `--secondary DEVICE` | Name the managed virtual station. |
| `--ap-interface DEVICE` | Name the virtual interface used by the private LAN and Wi-Fi AP. |
| `--gateway ADDRESS/PREFIX` | Specify the private gateway or let Nexus select a free subnet. |
| `--ssid SSID` | Set the private Wi-Fi name. The default is `Nexus`. |
| `--mobile SSID` | Supply the optional phone SSID. An empty string skips it. |
| `--migrate` | Allow recognized legacy services to be paused. Review [migration](migration.md) first. |
| `--release-p2p` | Allow release of a single idle Wi-Fi Direct device on radio contention. Disabled by default. |

## WAN

All state changes and connection tests accept `--dry-run`. A test can temporarily activate an idle device. It refuses to displace an active profile.

| Invocation | Effect |
| --- | --- |
| `nexus router wan list [--json]` | List saved profiles, enabled state, availability, connection details and recent health. |
| `nexus router wan status [--json]` | Show routing mode, manual pin, effective selection, last decision and link details. |
| `nexus router wan add` | Prompt for missing details or use the options below. Wi-Fi passwords are entered privately. |
| `nexus router wan edit NAME` | Prompt for one field or apply the specified profile options. |
| `nexus router wan remove NAME` | Remove a saved entry and its owned profile. The primary `home` entry stays until uninstall. |
| `nexus router wan switch NAME` | Verify a path and persist manual selection. Use `--strict` to suppress fallback or `--no-strict` to allow it. |
| `nexus router wan auto` | Clear the manual pin and resume automatic selection. |
| `nexus router wan test [NAME] [--json]` | Test one or all enabled profiles. Exit 1 if any attempted test fails or none succeeds. |
| `nexus router wan priority NAME VALUE` | Set priority from 0 to 65535. Lower wins at similar quality. |
| `nexus router wan enable NAME` | Include a link in discovery and selection. |
| `nexus router wan disable NAME` | Exclude a link and disconnect a managed Wi-Fi profile. Clear a manual pin first. |

### Profile options

| Option | Available on | Meaning |
| --- | --- | --- |
| `--name NAME` | add | Unique local profile name |
| `--type wifi` or `--type ethernet` | add | Create managed Wi-Fi or track connected NetworkManager Ethernet |
| `--ssid SSID` | add, edit | Upstream Wi-Fi name. A change needs a new password. |
| `--interface DEVICE` | add, edit | Use `auto` for the secondary station, an independent Wi-Fi adapter or an existing Ethernet device. External devices cannot be reassigned. |
| `--priority VALUE` | add, edit | Numeric preference. New optional links default to 200. |
| `--enabled` or `--no-enabled` | add, edit | Include or exclude the profile in Nexus selection. |
| `--metered` or `--no-metered` | add, edit | Change the metered flag used by policy. |
| `--rotate` | edit | Request a new password for an owned Wi-Fi profile. |

The CLI never takes a password as an argument. See [WAN examples](networking.md#wan) for interface selection, failover and strict mode.

## LAN

| Invocation | Effect |
| --- | --- |
| `nexus router lan status [--json]` | Report the private interface, configured subnet and gateway, assigned IPv4 addresses and NetworkManager sharing settings. |
| `nexus router lan clients [--json]` | Show IPv4 neighbors on the Nexus LAN with MAC address and neighbor state. |
| `nexus router lan dhcp [--json]` | Show shared-mode configuration and unexpired IPv4 leases when the interface-specific file is available. |
| `nexus router lan gateway ADDRESS/PREFIX [--dry-run]` | Validate and save the gateway. Applying a new address restarts active private Wi-Fi. Clients may need to renew DHCP. |

DHCP and DNS forwarding use NetworkManager shared mode. See [three views of a client](networking.md#three-views-of-a-client) for differences between neighbor, lease and station lists.

## Wi-Fi

| Invocation | Effect |
| --- | --- |
| `nexus router ap status [--json]` | Show the private SSID, interface, gateway, channel, security and association count. |
| `nexus router ap clients [--json]` | List associated stations and signal measurements where available. |
| `nexus router ap restart [--dry-run]` | Reactivate the AP and verify its gateway. Requires an enabled AP and running service. |
| `nexus router ap password reset [--dry-run]` | Replace the private WPA2 passphrase through a hidden prompt. Enter the new password twice. Clients need the new key. |
| `nexus router ap password show` | Display the saved AP password in an interactive terminal with sudo. Older derived keys require a reset first. |
| `nexus router ap enable [--dry-run]` | Persist enablement and start the AP if the service is running. |
| `nexus router ap disable [--dry-run]` | Stop the private AP and keep it disabled across service restarts. |

## Config

| Invocation | Effect |
| --- | --- |
| `nexus router config show` | Print the settings as JSON without credential material. |
| `nexus router config get KEY` | Read a dotted key such as `monitoring.interval`. Strings print as text, other values as JSON. |
| `nexus router config set KEY VALUE [--dry-run]` | Validate and commit a supported field. Use plain strings and JSON for numbers, booleans or lists. |
| `nexus router config validate` | Check the saved schema, UUIDs, relationships and ranges. |

See [the settings reference](configuration.md) for editable fields, limits and a sample configuration.

## Automation

JSON output goes to stdout without progress text or ANSI formatting. An inherited `--json` flag on a command without JSON support stops execution before any changes. Check the exit code before consuming it. A completed WAN test can return a diagnostic JSON report with exit 1. Timestamps are Unix seconds, latency and variation are milliseconds, loss is a fraction, and signal is in dBm.

| Source | Output shape |
| --- | --- |
| `status --json` | Object with `service`, `boot`, `active`, `ap`, `uplinks`, `links`, `last_check` and route details. Service measurements may be absent before the first cycle. |
| `wan list --json` | Object keyed by saved name. Check `enabled`, `available`, `connected`, `healthy` and `active` independently. |
| `wan status --json` | Object with `mode`, `manual`, `strict`, `active`, `uplinks` and the last decision. |
| `wan test --json` | Object keyed by profile, with probe results or a reason for skipping or failing. |
| `lan status --json` | Object containing `profile_active`, `gateway`, `gateway_assigned`, `subnet`, `ipv4` and sharing flags. |
| `lan clients --json` | Array of `ipv4`, `mac` and `state` records. State is a list of Linux neighbor flags. |
| `lan dhcp --json` | LAN status plus `leases_available` and `leases`. Each lease includes `ipv4`, `mac`, `hostname` and `expires_at`. A null expiration represents an unlimited lease. |
| `ap status --json` | Object containing `enabled`, `connected`, `ssid`, `interface`, `channel`, `client_count`, `gateway` and `security`. |
| `ap clients --json` | Array of `mac` and `signal_dbm` records. |

| Exit code | Meaning |
| --- | --- |
| 0 | Command completed successfully |
| 1 | Operational failure, missing dependency or unsuccessful test |
| 2 | Invalid command or arguments |
| 130 | Interrupted at the terminal |

`nexus router logs` forwards the journal reader's exit code. Keep reports private because they may contain identifying network metadata.

## VPN

See the [operator guide](vpn.md). `nexus vpn` opens the menu interactively and defaults to status in pipes. Mutations accept `--dry-run` for an action preview only. Use `--verbose` after a command for diagnostics.

| Command | Effect |
| --- | --- |
| `nexus vpn status [--json]` | Read live state and saved intent |
| `nexus vpn config [--json]` | Compare VPN settings with live preferences |
| `nexus vpn install` | Install the signed client and start its daemon |
| `nexus vpn setup [--hostname NAME]` | Interactive login. WSL uses client mode and skips LAN sharing |
| `nexus vpn up [--hostname NAME]` | Connect or request authentication |
| `nexus vpn down [--yes]` | Disconnect while keeping credentials. Only bypass the warning prompt from a safe console |
| `nexus vpn ip [--4 or --6] [--json]` | Print one address per line or a JSON object |
| `nexus vpn peers [--online or --offline] [--json]` | List visible peers without probing |
| `nexus vpn ping PEER` | Test a hostname or IP with bounded Tailscale probes |
| `nexus vpn routes [--json]` | Inspect advertisements and overlaps |
| `nexus vpn routes enable` | Add the active AP subnet |
| `nexus vpn routes disable` | Withdraw only Nexus-owned advertisements |
| `nexus vpn doctor [--json]` | Run read-only checks and network probes |
| `nexus vpn logs [-f] [--lines N]` | Read the last 50 journal lines by default, optionally follow |
| `nexus vpn logout` | Confirm LOGOUT to withdraw the managed route and forget the current login |
| `nexus vpn uninstall [--purge]` | Confirm REMOVE, then PURGE if erasing local state |
