# Changelog

## 0.6.0 (unreleased)

- Show CPU and RAM above the router in the live monitor. Details include per-CPU meters.
- Use the health sampling interval when identifying stale data and keep gateway probes separate from internet health.
- Preserve the active route when editing an inactive profile on a shared WAN adapter.
- Roll back verified VPN route changes if saving ownership fails and the provider state still matches.
- Preserve the VPN JSON flag across nested commands and validate WSL options in previews.
- Handle installer previews on Bash versions that reject empty arrays under nounset.

- Add an interactive host-aware menu and Router, VPN and System command groups.
- Move LAN, WAN, AP and router configuration under `nexus router`. Keep earlier commands as hidden aliases.
- Add standalone CLI backup, update, restore and removal.

## 0.5.0 (unreleased)

- Detect standalone WSL2 VPN clients and check OpenSSH without installing router services.
- Add optional Tailscale setup, peer inspection, redacted logs and VPN diagnostics.
- Manage the configured AP subnet independently of VPN connection state. Preserve externally configured routes and installations.
- Include configured VPN health in status and doctor without coupling VPN availability to WAN failover.

## 0.4.0

- Redesign `nexus watch` with live traffic charts, WAN health history and a scrollable Wi-Fi client table. Press `g` for expanded charts, `c` for clients or `d` for routing details.
- Show per-client transfer rates, connection time, signal and IP address from local station counters and the neighbor cache. No service restart is required.

## 0.3.1

- Save the AP band and channel in its managed profile before activation. Synchronize a matching older NetworkManager runtime profile and restore both files on activation failure.
- Move Python sources directly into `src/` while retaining the public `nexus` imports and executable.

## 0.3.0

- Renamed the private Wi-Fi group to `ap`. Use `nexus ap password reset` to enter a new passphrase twice and `nexus ap password show` to display it in a terminal.
- New AP passwords are stored in the root-only NetworkManager keyfile. Existing profiles keep their derived keys until reset. WAN storage is unchanged.

## 0.2.0

- Added a one-command Bash installer with source verification and a temporary build preview. Router setup remains an explicit step.
- Added hotspot name and channel checks to installation previews.
- Added `nexus watch` for interactive monitoring and plain snapshots. Both the dashboard and `nexus install --dry-run` work without sudo.
- Organized the CLI into `wan`, `lan`, `wifi` and `config` with one module per command. Earlier group names are no longer accepted. See [migration](docs/migration.md#updating-cli-scripts).
- Added LAN gateway updates, IPv4 neighbor inspection and interface-scoped DHCP lease reporting. Existing configuration keys and JSON fields remain compatible.
- Added typed settings, directory locking, schema migration and reversible profile changes.
- Added persistent manual selection, configurable emergency fallback, effective-route verification and per-link measurements.
- Added radio capability checks, AP boot recovery, scoped P2P release and SSH safeguards.
- Expanded mocked tests, package checks and operator documentation.

## 0.1.0

Initial Python CLI, two-uplink policy, shared IPv4 AP, systemd service and legacy migration.
