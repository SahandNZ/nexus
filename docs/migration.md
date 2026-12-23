# Migration and rollback

Use the local console on the server. Confirm a separate management path, save the existing scripts, unit files, NetworkManager profiles and private state in root-only storage, and identify the physical Wi-Fi device. Keep passwords out of shell history and issue reports.

## Updating CLI scripts

The current CLI uses `wan`, `lan` and `ap` with no aliases for the former group names. Update shell scripts, shortcuts and scheduled jobs before replacing the executable. An unrecognized group exits with code 2.

| Earlier group or task | Current command |
| --- | --- |
| `uplink` and its subcommands | `nexus router wan` with the same subcommand and flags |
| `wifi` and its subcommands | `nexus router ap` with the same subcommand and flags, except password rotation |
| `wifi password` | `nexus router ap password reset` |
| List wireless stations | `nexus router ap clients` |
| Inspect IPv4 neighbors or leases | `nexus router lan clients` or `nexus router lan dhcp` |
| Change the private IP and prefix | `nexus router lan gateway ADDRESS/PREFIX` |

For an existing AP, the original passphrase cannot be displayed from a derived key. To migrate during an upgrade, stop the service locally with `nexus router stop`, upgrade the CLI, run `nexus router ap password reset` while stopped, then run `nexus router start`. Verify the AP with `nexus router ap status`. Resume the service even if you cancel the reset.

The spelling `access-point` is also unsupported. Keep the existing `ap.*` and `uplinks.*` configuration keys, the `--ap-interface` installation option and the `ap` and `uplinks` JSON fields. The CLI grouping change does not require a network reinstall or a new state schema.

## Earlier shell and WAN services

Nexus checks the legacy service start command before pausing or restoring it. Custom wrappers or ambiguous commands require local review. Compare `systemctl cat nexus-wifi.service` and `systemctl cat nexus-wan.service` with the saved originals before retrying.

1. Inspect `nmcli device status`, `iw dev`, `iw phy`, `ip -4 route show` and `systemctl is-active nexus-wifi nexus-wan`. Confirm the primary profile has autoconnect. Wait for temporary interface cleanup timers to finish.
2. Keep the existing uplinks and AP on a common supported channel for a single-radio test. Confirm the adapter advertises two managed stations plus one AP. Use an independent adapter if needed.
3. Review and bootstrap the new CLI. If more than one connected Wi-Fi device is present, add `--primary DEVICE` to both installation commands. Use `--primary-name LABEL` to keep a preferred local profile name.

```bash
sudo python3 -I bootstrap.py --install
nexus router doctor
nexus router setup --dry-run --migrate
nexus router setup --migrate
nexus router status
nexus router wan test
```

4. Reuse the desired private SSID, gateway and password to keep clients paired. Enter the existing phone SSID when prompted. Confirm `INSTALL` only after reviewing the summary. Nexus tracks the former name and enabled/running state of recognized units. It retains the old scripts and profiles. A temporary test station is removed only after verifying its UUID, physical radio and interface index.
5. If the second station fails with a busy radio, inspect Wi-Fi Direct usage. Only when Wi-Fi Direct is idle and release is acceptable, run `nexus router config set release_p2p true`. The installer also accepts `--release-p2p`. The daemon can release a single matching non-netdev P2P device after an activation conflict. This can interrupt discovery. A reboot may be necessary to restore Wi-Fi Direct.

## Python v0.1

Stop the running router using the **old executable** from the console. Use the [upgrade steps](installation.md#upgrades). The loader recognizes the original flat state, maps primary to `home` and the phone to `mobile`, and retains UUIDs and recovery metadata. A successful change writes schema version 2. The old program cannot read this schema. Downgrading requires restoring the matching state, profiles and executable together. Do not run a fresh install over a working state file.

## Verification and rollback

Test DHCP, SSH to the private gateway, DNS and HTTPS from a client with its own cellular data disabled. Test both manual directions, return to auto, turn off an upstream, restore it and check the last decision. Verify offline AP access and reboot recovery before relying on remote administration.

If installation cannot activate the AP it attempts restoration. For an interrupted installation with valid state, inspect the journal and run `nexus router uninstall --dry-run` locally before `nexus router uninstall`. An unverified leftover interface or unknown unit requires local inspection. A successful uninstall restores recognized legacy service flags and the previous primary label if still managed. A transient station, Wi-Fi Direct discovery and interrupted sessions cannot be reconstructed.
