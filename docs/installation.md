# Installation and removal

[Documentation](README.md) · [Migration](migration.md) · [Installation options](commands.md#installation-options)

## System CLI

The one-command installer needs Linux, Bash, curl, coreutils, `/usr/bin/python3` 3.10+ and sudo for non-root users. It installs the command separately from router setup.

```bash
curl -fsSL https://raw.githubusercontent.com/SahandNZ/nexus/main/install.sh | bash
```

The command runs code from the current `main` branch. To inspect the script first, download it into a fresh directory and read it before running it.

```bash
curl -fsSLo install.sh https://raw.githubusercontent.com/SahandNZ/nexus/main/install.sh
less install.sh
bash install.sh --dry-run
bash install.sh
```

The script downloads a specific Git commit over HTTPS, checks its SHA-256 digest and builds a standalone Python executable in a temporary directory. The preview verifies the version and dashboard entry point without sudo. A normal installation also asks for sudo when needed and installs the command at `/usr/local/bin/nexus`. The checksum protects the archive relative to the script you trust. If verification fails, stop and review the source before retrying.

The script leaves OS packages, network profiles, routes, firewall and systemd unchanged. You can also build directly from a reviewed checkout with `sudo python3 -I bootstrap.py --install`. Follow the [upgrade steps](#upgrades) before replacing a running installation.

## Router requirements

Use a local console with a recovery path. Router setup requires systemd, NetworkManager and a connected Wi-Fi profile with autoconnect enabled. On Ubuntu, install missing packages as needed.

```bash
sudo apt install python3 network-manager iw iproute2 iputils-ping dnsmasq-base wpasupplicant
```

## Preview and configure the router

```bash
command -v nexus
nexus system version
nexus router doctor
nexus router setup --dry-run
```

Verify that the selected executable is `/usr/local/bin/nexus`. The bootstrap packages only the Python sources into an isolated zipapp. The CLI uses that trusted system path for privilege elevation and systemd. Run `nexus router setup` once the preflight is clear, then `nexus router status`. The installer writes recovery state before pausing legacy services. It creates root-only keyfiles with fresh UUIDs, sets a local name for the primary connection, enables `nexus-router.service` and waits up to 75 seconds for the AP. If activation fails it attempts to undo these steps. Re-running install refuses an existing unit or state directory.

Enter the private AP password twice when prompted. The optional phone hotspot has a separate password.

The default access point is named `Nexus`. For a new installation the planner chooses a free /24 from 10.42.0.0/16 by inspecting main-table routes. A recognized legacy AP can retain its existing gateway. To use a different private subnet or custom virtual devices, pass the same options to the dry run and installation.

```bash
nexus router setup --dry-run --ssid "Lab network" --gateway 10.79.0.1/24 --ap-interface labap0 --secondary labwan0
```

Select a free subnet. Existing routes, including container networks, can overlap. Radio and regulatory support still have to be verified by actual association.

For a phone backup, turn on its hotspot and check the exact, case-sensitive SSID before setup.

```bash
nexus router setup --mobile "Phone Hotspot" --dry-run
```

This compares the hotspot with NetworkManager's cached scan results. A channel mismatch prevents simultaneous use on a single-channel radio. The check can also warn about capitalization differences or an absent phone. You can still save a backup for later. Only a real connection verifies the password and forwarding.

## Verify a new installation

```bash
nexus router status
nexus router wan status
nexus router lan status
nexus router ap status
```

Check that the service is active and enabled for boot. The private profile should have its configured gateway assigned and use shared IPv4. Join the SSID on a second device and compare `nexus router ap clients`, `nexus router lan dhcp` and `nexus router lan clients` using the [client checklist](networking.md#three-views-of-a-client). Test local access and external HTTPS separately.

## Upgrades

Stop a working service locally with `nexus router stop` before replacing the executable. This lets the old cleanup logic remove the resources it owns. Keep a protected copy of the previous executable, installation state and managed NetworkManager profiles for recovery. Review the new source, rerun the one-command installer or the bootstrap with `--install`, run `nexus router config validate`, then `nexus router start`. See [migration](migration.md) for v0.1 and older scripts.

## Removal

```bash
nexus router uninstall --dry-run
nexus router uninstall
```

Confirm locally with `REMOVE`. Verify the original profile, its route and any restored legacy services. The CLI remains available. To retire the executable, verify ownership and remove only the bootstrap copy after uninstalling the service. Do not remove state by hand during a partial failure.

## Developer packages

Use a virtual environment for `pip install -e .` or the wheel. Both expose `nexus` for development. Build the standalone executable without installing it using `python3 -I bootstrap.py`. System provisioning requires the root-owned bootstrap copy. Never run the service from a user-writable virtual environment.
