# Nexus documentation

[Project overview](../README.md) · [All commands](commands.md) · [Settings](configuration.md) · [Troubleshooting](troubleshooting.md)

## Start here

| Situation | Guide |
| --- | --- |
| Remote access and WSL2 | [Optional VPN](vpn.md) |
| First installation on a Linux host | [Requirements, setup and removal](installation.md) |
| Existing Nexus service or scripts | [Command changes, upgrades and rollback](migration.md) |
| A working router to manage | [WAN, LAN and Wi-Fi walkthrough](networking.md) |
| Live routes, traffic and signal quality | [Dashboard controls and examples](networking.md#live-dashboard) |
| A client connects but cannot browse | [Troubleshooting by symptom](troubleshooting.md) |
| A script needs structured output | [JSON and exit codes](commands.md#automation) |

## Operator reference

| Topic | Where to look |
| --- | --- |
| Internet connections | [Save and test profiles](networking.md#wan) · [Pin a route](networking.md#manual-selection) · [Automatic selection](networking.md#automatic-selection) |
| Private IPv4 network | [Read LAN state](networking.md#lan) · [Review DHCP leases](networking.md#three-views-of-a-client) · [Change the gateway](networking.md#change-the-gateway) |
| Wireless access point | [Manage Wi-Fi](networking.md#wi-fi) · [Radio limitations](networking.md#radio-planning) |
| Persistent settings | [Configuration keys](configuration.md) · [Sanitized example](config.example.json) |
| Safety and recovery | [Security](../SECURITY.md) · [Recovery steps](migration.md#verification-and-rollback) · [Hardware checklist](troubleshooting.md#physical-validation-still-required) |

## Development

Read [architecture](architecture.md) for ownership, locks and policy decisions. [Contributing](../CONTRIBUTING.md) covers the test suite and build commands. [GitHub preparation](github.md) and the [changelog](../CHANGELOG.md) cover publication and version history.

Use synthetic names and addresses when sharing diagnostics. Status exports, DHCP leases and Wi-Fi client lists can identify local devices.
