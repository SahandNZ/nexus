# Troubleshooting and hardware acceptance

Start with `nexus router doctor`, `nexus router status --json`, `nexus router wan status` and `nexus router logs -f`. Use a local console before attempting recovery.

| Observation | Checks |
| --- | --- |
| AP missing at startup | Allow the initial wait of up to 30 seconds. Check `iw dev`, radio combinations, legal channels, device ownership and subnet overlap. |
| Resource busy on a second station | Check Wi-Fi Direct sessions and the radio's total interface count. Review [P2P release](migration.md). |
| Saved network never connects | Inspect `nmcli device wifi list`, the station channel, enabled state and shared interface occupancy. A second physical adapter may be required. |
| Authentication error | Re-enter the credential with `nexus router wan edit NAME --rotate`. Verify that the hotspot supports WPA2-Personal. |
| Selected route differs | Compare `ip -4 route show default`, `ip -4 rule` and `ip -4 route get 1.1.1.1`. NetworkManager penalties can change metrics. A VPN can intercept a more specific path. |
| ICMP probes fail | Check signal, gateway, captive portal and ICMP filtering. Verify DNS and HTTPS separately. |
| LAN works without internet | Check `nexus router wan test`, client routes, IPv4 forwarding policy, UFW and Docker subnet overlap. Keep existing firewall protections in place. |
| State or profile conflict | Avoid deleting devices or profiles by name. Verify UUID, ifindex and systemd ownership. Use the protected backup during local recovery. |

## A client cannot get online

Follow the path from the client to the internet. Stop at the first failed step.

1. Run `nexus router ap status` and `nexus router ap clients`. If the device has not associated, check its passphrase, supported band and channel.
2. Run `nexus router lan status`. Check the active profile, subnet, assigned gateway and shared IPv4 method.
3. Run `nexus router lan dhcp`. If `leases_available` is false, check the address directly on the client. A distribution can store its lease file elsewhere. If the client lacks an address, renew DHCP and inspect the service journal.
4. Ask the client to reach the private gateway, then check `nexus router lan clients`. A stale neighbor can outlive a connection. A client with a static address can be missing from the lease file.
5. Run `nexus router wan status` and `nexus router wan test`. If the host can reach the internet, test DNS and HTTPS on the client and review forwarding policy.

If a script fails with “invalid choice”, check the [command group changes](migration.md#updating-cli-scripts) and confirm the installed executable with `command -v nexus`.

## A saved AP password is rejected

A temporary NetworkManager profile under `/run` can override the saved profile under `/etc` despite having the same UUID. Version 0.3.1 writes the AP channel and band to the saved profile. On activation it also updates a matching temporary copy after verifying ownership, permissions, UUID, interface and AP mode. No new temporary AP copy is created.

Follow the [upgrade steps](installation.md#upgrades) from a local console. After starting the service, check `nexus router ap status` and reconnect a client using the saved password. Confirm association with `nexus router ap clients` and DHCP with `nexus router lan dhcp`. A running service alone does not establish that authentication succeeded.

## Physical validation still required

1. Install with one upstream and verify a client receives DHCP, resolves DNS and reaches the private gateway over SSH where allowed.
2. Add a second same-channel station and inspect the three interfaces. Check station signal, negotiated WPA2/CCMP and client association after rotating the AP password.
3. Compare route lookups and client HTTPS before and after manual selection. Force an invalid credential in a disposable profile and verify the earlier working route and station are restored.
4. Test loss of one ICMP target, loss of both uplinks, manual fallback, strict behavior, automatic recovery, DHCP gateway changes and VPN coexistence.
5. Boot with no upstream and confirm local access. Reconnect on the same channel. Test other channels only with console access.
6. Verify uninstall, reinstall, reboot and legacy rollback. Check that unrelated firewall rules, Docker connectivity and network profiles remain intact.
