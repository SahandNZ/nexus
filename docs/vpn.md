# Private remote access

[Command reference](commands.md#vpn) · [Router setup](installation.md) · [Tailscale CLI](https://tailscale.com/kb/1080/cli)

Use device addresses for SSH to the Zenbook or WSL. Only share a subnet when a remote device needs to reach a separate LAN host. No VPS, port forwarding or public IP is required.

```mermaid
flowchart LR
    W[Dell WSL2] <-->|Tailscale| Z[Zenbook running Nexus]
    W -. hosted by .-> D[Windows at NTNU]
    M[MacBook or Android] <-->|Tailscale| Z
    Z --> L[Home LAN 10.42.0.0/24]
    Z --> A[Archer A8 WDS]
    Z --> B[Android hotspot]
```

Peers try a direct encrypted path. NAT or outbound filtering can force a relay. A successful DERP ping confirms peer reachability. Test application ports separately. Tailscale handles address changes and reconnects after WAN switches and reboots. The router never restarts it during failover. Existing sessions may pause or reset during outages.

## Prepare access controls

Use a personal tailnet and follow institutional device and network policies. Review [access controls](https://tailscale.com/kb/1018/acls) before adding machines. Remove broad allow-all access and grant only the intended identities access to the router, specific LAN destinations and required ports. Check policy tests and local host firewalls. Route approval and traffic authorization are separate. Subnet routing normally uses source NAT, so LAN services may see the router as the source. Keep OpenSSH keys, host-key verification and server authentication enabled. Keep a local console available.

## Dell to home walkthrough

1. Choose **one** Dell endpoint. For independent WSL2, leave Windows signed out and stop its Tailscale client. Use a systemd-enabled Linux distribution with TUN available and follow the [official Linux packages](https://pkgs.tailscale.com/stable/). Inside WSL run `sudo systemctl enable --now tailscaled` then `sudo tailscale up --accept-dns=false --accept-routes=false`. Authenticate in the browser. Keep WSL running when you need inbound access. Verify `tailscale ip -4` and check the [WSL2 MTU guidance](https://tailscale.com/kb/1295/install-windows-wsl2). Avoid simultaneous Windows and WSL tunnels.
2. For the **Windows alternative**, leave the WSL client disconnected, install [Tailscale for Windows](https://tailscale.com/download/windows) and sign in to the same tailnet as the router. Leave exit nodes off. Check `tailscale status` and `Get-NetRoute -DestinationPrefix 0.0.0.0/0` in PowerShell. Record the Wi-Fi gateway and normal internet egress before testing. Neither Dell mode needs to advertise any subnet.
3. On the installed Zenbook router with the 0.5.0 CLI, run the following from a private console.

```bash
nexus vpn install
nexus vpn setup
nexus vpn status
nexus vpn ping dell-wsl
```

Use the actual peer name or IP from `nexus vpn peers`. Installation uses a temporary [signed APT source](https://pkgs.tailscale.com/stable/) on Ubuntu 22.04, 24.04 or 26.04 and Debian 12 or 13 on amd64, arm64 or armhf. Use the official packages for other systems and future upgrades. Existing installations retain their service boot policy. The wizard can install missing software, starts the daemon and displays a private login link when required. Follow it within two minutes. Approve the device if required. Ctrl+C stops the wizard. Rerun setup to resume completed steps. Decline LAN sharing for peer-only access.

4. To reach home devices, first verify the AP, network overlap, IPv4 forwarding and firewall. Use the explicit command if you skipped sharing during setup.

```bash
nexus lan status
nexus vpn routes enable
nexus vpn routes --json
nexus vpn doctor
```

5. In [Machines](https://login.tailscale.com/admin/machines), select the Zenbook, edit route settings and approve only the expected home subnet, here `10.42.0.0/24`. Follow the [subnet guide](https://tailscale.com/kb/1019/subnets). A local advertisement alone does not establish approval. A dash or JSON null means unknown. Verify that Dell advertises nothing using `tailscale get --json` on Dell and review the admin console. Never advertise NTNU, WSL, Docker or WAN ranges.
6. On independent WSL, review every approved route before optionally enabling imports with `sudo tailscale set --accept-routes=true`. This accepts other available routes too. Check `ip route get 10.42.0.1`, `tailscale ping zenbook` and a permitted LAN service. Use the actual overlay IP if DNS is disabled. In Windows mode run `tailscale ping zenbook` and `Test-NetConnection 10.42.0.1 -Port 22`. From WSL separately try `ip route get 10.42.0.1` and `ssh sahand@10.42.0.1`. WSL NAT and mirrored networking differ. A Windows route alone cannot prove WSL connectivity. With Windows signed out, Windows itself has no implicit access through the WSL node.
7. For direct OpenSSH, use `ssh sahand@ZENBOOK_OVERLAY_IP` or `ssh USER@WSL_OVERLAY_IP` with the real address and an already listening sshd. Verify fingerprints through the existing trusted SSH path. Existing aliases and ProxyJump stay available. No Tailscale SSH server is needed.
8. Recheck the Windows gateway, WSL `ip route get 1.1.1.1`, Zenbook `nexus wan status` and normal egress. Confirm no exit node and no Dell advertisements. During a planned failover to the Android hotspot, repeat the peer ping and LAN service test after WAN recovery and again on return to the Archer. Check `nexus vpn doctor` after each switch.

## Settings

Old configurations default to the [example VPN section](config.example.json). Provider is `tailscale`. The independent `enabled` and `subnet_router` booleans record intent from up/down and routes enable/disable. Down preserves saved advertisements for reconnection. Use `nexus config set vpn.advertise_lan false` to block new advertisements after disabling any managed route. The safety settings `accept_routes`, `accept_dns` and `exit_node` must stay false. External preferences are observed separately. Nexus does not reset a running client. Review external settings before resuming a stopped client.

A private ownership record tracks the package, local route and device ID. Existing advertisements are left under external control. Avoid concurrent edits in other clients during changes. Disable managed sharing before changing the AP gateway, switching accounts or removing Nexus. The router snapshot updates on the next monitoring cycle. Older running monitors need a planned service restart to publish VPN intent for unprivileged status.

## Other clients

Install the official [macOS or Android client](https://tailscale.com/download), sign in and allow the VPN profile. Leave exit nodes off and verify subnet route acceptance. On macOS use `route -n get 10.42.0.1` and test SSH. On Android disconnect from home Wi-Fi and open an authorized LAN service over cellular. Review overlap with local networks and other VPN applications.

## Diagnostics and rollback

Use the [complete command list](commands.md#vpn). A failed doctor check exits 1. UNKNOWN can indicate insufficient journal or firewall permissions, missing tools or unavailable control-plane evidence. Inspect `tailscale get --json`, `tailscale netcheck` and `nexus vpn logs --lines 100` locally. Redaction is best effort. Never post raw logs or login URLs. If the client lacks JSON preferences, upgrade before changing routes. Review forwarding restrictions including NetworkManager shared-mode reject rules. Nexus does not rewrite them. Resolve conflicts with narrowly scoped administrator-reviewed policy and repeat a real LAN test.

From a safe console, run `nexus vpn routes disable`, revoke approval in Admin, then `nexus vpn down`. For permanent removal use `nexus vpn uninstall`. External installations remain available. Normal managed removal retains local state for a manual official reinstall. Use `--purge` only during managed removal to erase all saved local Tailscale identities. Revoke stale devices separately in Admin. The router, AP and WAN continue operating independently.
