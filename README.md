# Nexus Wi-Fi Router

Turn a Linux machine into a private Wi-Fi router. Share a home connection, keep a phone hotspot as backup, and reach local services even when the internet goes down. Manage it all from the `nexus` command line.

**Experimental 0.6.0** · Linux · NetworkManager · systemd · Python 3.10+ · No third-party Python runtime dependencies

[Quick start](#quick-start) · [Operator guide](docs/README.md) · [CLI reference](docs/commands.md) · [Migration](docs/migration.md) · [Troubleshooting](docs/troubleshooting.md)

## Interactive menu

Run `nexus` in a terminal. Use ↑ and ↓ to navigate, Enter to select, Esc to go back and Q to exit. Dashboard and Diagnostics summarize the host. Setup offers Router, VPN or both in sequence. WSL hides router options. For automation use the explicit commands below. See [system maintenance](docs/commands.md#system) for CLI updates and rollback.

## Choose a command

| I want to… | Start here | What it controls |
| --- | --- | --- |
| Check the whole router | `nexus router status` | Service, boot state, selected path, Wi-Fi and recent measurements |
| Monitor live traffic | [`nexus router watch`](docs/networking.md#live-dashboard) | CPU, RAM, current route, transfer rates, WAN quality and Wi-Fi clients |
| Choose an internet connection | [`nexus router wan`](docs/networking.md#wan) | Saved profiles, link tests, priorities and failover |
| Inspect the private network | [`nexus router lan`](docs/networking.md#lan) | IPv4 gateway, subnet, neighbors and DHCP leases |
| Manage the wireless network clients join | [`nexus router ap`](docs/networking.md#wi-fi) | Access point, connected stations and password |
| Reach home remotely | [`nexus vpn`](docs/vpn.md) | Optional Tailscale peers and LAN routing |
| Tune the router | [`nexus router config`](docs/configuration.md) | Persistent settings and validation |

A phone hotspot that **supplies internet** belongs to `wan`. The private network that **your devices join** belongs to `ap`. Use `lan` to see what happens after a device joins.

```mermaid
flowchart LR
    subgraph WAN["WAN · Internet connections"]
        H["Home Wi-Fi"]
        P["Phone hotspot"]
        E["Optional Ethernet"]
    end
    H --> R["Nexus chooses an IPv4 route"]
    P --> R
    E --> R
    R --> L["LAN · Gateway, DHCP, DNS forwarding and NAT"]
    L --> A["Wi-Fi · Private access point"]
    A --> C["Phones and laptops"]
    L <--> S["Local services"]
```

## Before you start

- **Keep a local console available.** A route change can interrupt SSH. Restarting Wi-Fi or changing the gateway can disconnect clients. Existing installations should follow [migration and rollback](docs/migration.md).
- **Check the radio.** The primary adapter must support a Wi-Fi station and an AP together. A simultaneous phone connection on that radio requires two stations plus an AP. Nexus uses one channel per primary radio. An independent adapter can handle a different channel.
- **Check the host.** Connect the primary Wi-Fi through NetworkManager and enable autoconnect. Choose a private subnet that avoids upstream, container and VPN routes. Review [security and metered traffic](SECURITY.md).

Tests cover simulated router operations and real Linux routes in an isolated network namespace. Read-only checks have also run on physical Wi-Fi hardware. Follow the [hardware checklist](docs/troubleshooting.md#physical-validation-still-required) to verify association, forwarding and recovery on your machine.

## Quick start

On Linux with Bash, curl and Python 3.10+, install the CLI with one command.

```bash
curl -fsSL https://raw.githubusercontent.com/SahandNZ/nexus/main/install.sh | bash
```

This executes the [installer](install.sh) from `main`. It verifies a pinned source archive and installs `/usr/local/bin/nexus` using sudo when needed. Your current Wi-Fi, routes and services stay unchanged. See [installation options](docs/installation.md) to inspect the script, preview the build without sudo, or install from a checkout.

Check the host and preview the network configuration. On Ubuntu, [install any missing system dependencies](docs/installation.md#router-requirements) first.

```bash
nexus router doctor
nexus router setup --dry-run
```

Review the selected station, private gateway and any detected older services. When ready, install the networking service **from a local console**.

```bash
nexus router setup
nexus router status
nexus router lan status
```

1. Enter a phone hotspot SSID or leave it blank to start with one internet connection.
2. Confirm with `INSTALL`. Enter the private Wi-Fi password twice and any requested hotspot password at the hidden prompts. Use 8–63 printable ASCII characters.
3. Join the private SSID, normally `Nexus`, from another device. Check its address and test access to the gateway. Then verify DNS and HTTPS with cellular data disabled on that client.

Router setup enables `nexus-router.service` at boot. See [installation options](docs/installation.md) for custom interfaces, SSIDs and subnets.

## Everyday tasks

### Watch the network

Run `nexus router watch -n 1` to refresh the dashboard every second without sudo. The **SYSTEM** panel above **ROUTER** shows CPU usage and used/total RAM. Press **d** to see individual logical CPUs.

![Nexus watch showing the home route, live transfer rates, WAN health graphs and three Wi-Fi clients](docs/watch.svg)

In this simulated 0.4.0 example, the star marks `home` as the active path. Its RTT is 18 ms with no packet loss. The mobile backup still answers probes, but its recent samples show 8% loss. Press **g** to compare both connections over time, including jitter and signal strength.

The **CLIENTS** table at the bottom lists one row per connected device. Use **↑ / ↓** to scroll or press **c** to focus on clients. Press **d** for routing details, **p** to pause, **r** to refresh or **q** to quit. Host routes and counters work before router setup. See [dashboard controls and chart scales](docs/networking.md#live-dashboard).

```bash
nexus router watch --once
nexus router watch --count 3 -n 1
```

### Use a phone as backup

The installer calls the primary Wi-Fi `home`. If you supplied a hotspot during setup, it already exists as `mobile`. Otherwise save it once.

```bash
nexus router wan add --name mobile --ssid "Phone Hotspot" --metered
```

Test connectivity, select the phone and return to automatic selection.

```bash
nexus router wan list
nexus router wan test mobile
nexus router wan switch mobile --dry-run
nexus router wan switch mobile
nexus router wan status
nexus router wan auto
```

Manual selection persists across service restarts and reboots. By default Nexus can use a healthy alternative during an outage and return to the requested link when it recovers. [Strict mode](docs/networking.md#manual-selection) has limits on hosts with VPNs, IPv6 or policy routing.

### Manage the private AP password

Use a private terminal. Reset asks twice and can interrupt connected clients. The new AP passphrase is stored in the root-only NetworkManager keyfile. Older installations need one reset before the saved password can be displayed. This leaves WAN credentials alone.

```bash
nexus router ap password reset
nexus router ap password show
```

### Diagnose a client connection

```bash
nexus router ap status
nexus router ap clients
nexus router lan dhcp
nexus router lan clients
```

These checks show wireless association, DHCP assignment and recently observed IPv4 traffic. The lists can differ. See [how to read the client lists](docs/networking.md#three-views-of-a-client).

### Change a setting safely

```bash
nexus router config get monitoring.interval
nexus router config set monitoring.interval 10 --dry-run
nexus router config set monitoring.interval 10
nexus router config validate
```

For scripts, use `nexus router status --json`, `nexus router wan status --json`, `nexus router lan status --json` or `nexus router ap clients --json`. See the [command reference](docs/commands.md) for all options and exit codes.

## Private remote access

Install the CLI using the [quick start](#quick-start) curl command. Existing router installations keep VPN disabled. Run `nexus vpn setup` on the router after reviewing the [VPN guide](docs/vpn.md). You can use ordinary OpenSSH between peers without sharing the LAN.

For a standalone WSL2 peer, install only the CLI. Skip router provisioning. In WSL run the following, then open the private login link and use the router name or address shown in the peer list.

```bash
nexus vpn setup --hostname dell-wsl
nexus vpn doctor
nexus vpn peers --online
nexus vpn ping zenbook
```

## How failover works

Nexus probes each enabled, connected link about every five seconds. One responding internet target is enough for a successful round. Two completely missed rounds normally permit failover. With about 30 seconds of history, the router can switch for a 20% quality improvement. A lower numeric priority wins when scores are close.

The service checks the actual IPv4 route after a switch. It can keep the private AP up without a working WAN when the hardware permits. Switching can reset existing sessions. ICMP checks do not test website or DNS availability. Read [routing and recovery](docs/architecture.md#health-and-policy) for details.

## Stop or remove Nexus

Use `nexus router stop` for a temporary stop and `nexus router start` to resume. To remove the networking setup, use the local console.

```bash
nexus router uninstall --dry-run
nexus router uninstall
```

Confirm with `REMOVE`. The standalone CLI stays installed. [Removal and recovery](docs/installation.md#removal) explains which resources are restored.

## Development

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
nexus --help
python -m unittest discover -s tests -v
python -I bootstrap.py
python tests/integration/package_help.py dist/nexus
python -m pip wheel --no-deps . -w dist
```

CI targets Python 3.10–3.14. [Contributing](CONTRIBUTING.md) covers linting, type checks, coverage and optional isolated routing tests. Read the [source layout](docs/architecture.md#source-layout) and [changelog](CHANGELOG.md) before extending the CLI.

## Roadmap

- Validate installation, channel contention, service recovery and rollback on physical radios.
- Evaluate optional DNS or HTTPS health checks on networks that filter ICMP.
- Test additional radio combinations, WPA3 and NetworkManager checkpoints for remote recovery.
