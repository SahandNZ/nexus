# Architecture

[Documentation](README.md) · [CLI reference](commands.md) · [Operator walkthrough](networking.md)

The router CLI and systemd service share one validated state file. The menu launches the same commands as a shell user, preserving privilege checks and cancellation. WSL clients keep independent VPN settings. Command modules define arguments and format output. The service layer coordinates changes, the network adapters run Linux tools, and the selection policy operates on measurements.

| CLI group | Responsibility | Sources |
| --- | --- | --- |
| `router wan` | Manage internet profiles and choose the effective IPv4 route | NetworkManager, kernel routes, interface-bound probes |
| `router lan` | Inspect addressing, IPv4 neighbors and DHCP leases, and update the private gateway | Shared profile, kernel neighbor table, NetworkManager's dnsmasq lease file |
| `router ap` | Manage the private AP and read associated wireless stations | NetworkManager and `iw` |
| `router config` | Validate, read and update settings | Private state and owned keyfiles |

The LAN and Wi-Fi controls refer to the same managed interface in this version. The gateway command uses the same validation, profile update and rollback path as `config set ap.gateway`. LAN observations are scoped to the saved profile UUID and subnet. The DHCP command reads lease data on demand and leaves it out of the public health snapshot.

## Source layout

The `src/` directory maps directly to the Python package `nexus`. Editable installs and wheels use the mapping in `setup.py`. The standalone build stages the same modules under `nexus/` inside the executable.

```text
src/
  __main__.py             python -m nexus
  cli/
    main.py               parsing, elevation and exit codes
    wizard.py             terminal navigation and command selection
    dashboard.py          live terminal display and plain snapshots
    registry.py           explicit command registry
    commands/             one module per command
      wan/ lan/ ap/ config/
  core/                   typed configuration, migration reader and locking
  installation/           preflight, provisioning, rollback and legacy services
  network/                NetworkManager, LAN, Wi-Fi, SSH, probes and routes
  services/               switching, selection policy, traffic, settings and status
  router.py               daemon and service cleanup
  policy.py               sample scoring
  system.py               command and filesystem adapters
tests/
  integration/            packaged entry points and optional namespace check
  test_*.py               unit and mocked service tests
docs/                     operator and contributor guidance
.github/workflows/        CI
bootstrap.py              standalone build and trusted CLI installation
install.sh                verified source download and CLI setup
setup.py                  package discovery and source mapping
pyproject.toml            wheel metadata and console entry point
```

## Optional VPN

The [VPN guide](vpn.md) describes the client and subnet router. `src/vpn/service.py` coordinates desired state and ownership. The registry selects the Tailscale adapter. Network checks observe the active AP and kernel routes. Only two intent flags enter the public router snapshot. The monitor never launches VPN tools.

## Health and policy

Each cycle reads fresh validated settings while holding an advisory lock on the installation directory. Atomic replacements keep readers from seeing partial JSON. Profile and settings edits verify their snapshot under the lock after any password prompts. Privileged CLI operations also serialize on the installed executable so service cleanup can acquire the state lock independently. The service reconciles missing interfaces on a slower discovery interval. A slow driver operation or manual switch can delay one or more rounds.

The quality score is median RTT in milliseconds plus half the population standard deviation plus 400 times the loss fraction. The policy can add a configured penalty to metered scores. Status reports mean latency, variation and the unadjusted score separately. Each ping process has a four-second deadline. A timeout affects only that probe. Gateway probes are diagnostic. If a configured target is also the current gateway, its reply is counted only as a gateway measurement. Choose distinct off-link targets for accurate loss statistics. One responding internet target suffices for the current round. A completely silent link normally needs two missed rounds before a failover. Seven rounds at five seconds span the default 30-second quality window. VPN and priority changes preserve WAN history. Changing probe targets or timing starts fresh samples, as does replacing a profile on the affected link. Within 5% of the best score a lower numeric priority can win. Equal priority keeps the current healthy link until the improvement threshold is met, regardless of profile names. Otherwise a challenger normally needs a 20% improvement.

NetworkManager owns the base routes and dynamic gateways. Nexus adds a temporary default with metric 77 and protocol 177 only when necessary. It records the route signature separately, verifies lookups to all probe targets, and removes only matching routes. Minimized changes reduce disruption to other services. Unknown defaults suspend route management. A failed manual operation attempts to restore its previous station and owned route before releasing the lock.

Manual mode persists the requested profile, even while an emergency fallback is in use. With strict selection, the daemon requests an unreachable IPv4 default when the pin has no replies. Higher-priority defaults, more specific routes, other tables, time between checks, service outages and IPv6 limit enforcement. This mechanism cannot guarantee traffic isolation.

## Network and ownership

The original station profile stays under NetworkManager control. Owned Wi-Fi profiles have separate UUIDs. The daemon records kernel interface indexes at virtual-device creation and checks them before deletion. Additional saved Wi-Fi networks can share a station. Only one profile on that station can be connected at a time. Automatic discovery uses idle devices and can retry a returned manual pin. It does not continually disconnect a healthy station to benchmark alternatives.

The AP follows an active primary-radio station where possible. Without one it keeps its existing channel or uses the fallback. A different-channel uplink may require manual AP reconfiguration or a separate radio. Wi-Fi Direct release is disabled by default. The daemon requires a busy secondary station, one matching radio, a single non-netdev P2P identifier and no visible active P2P group or client.
