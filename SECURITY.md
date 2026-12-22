# Security and operational scope

Nexus runs privileged Linux commands. Review the checkout before bootstrapping it. The production systemd unit invokes the root-owned zipapp in isolated Python mode. Keep the executable, its parent directories and the system Python installation protected. Do not grant passwordless sudo for user-writable code.

NetworkManager keyfiles under `/etc/NetworkManager/system-connections` contain password-equivalent derived keys. Their required mode is 0600. Nexus requests passphrases privately on a terminal. Never include credentials, keyfiles, private installation state, logs or unredacted status in public reports. LAN and Wi-Fi reports may include client hostnames, IP addresses, MAC addresses and lease times. Redact them before sharing diagnostics. Service health under `/run/nexus-router/health.json` is locally readable and includes network metadata. Installation state and ownership markers are private. Probe traffic is sent to configured IPv4 targets even with a single active link.

Keep console access during changes. Nexus checks SSH session information when available before requesting privilege. A shell, privilege wrapper or remote service can hide that information. There is no timed remote recovery guarantee. Rollback is best effort if a device vanishes, a profile changes externally or power is lost.

The route policy handles the main IPv4 default path. Strict selection is not a security boundary. Policy rules, split networks, IPv6, DNS and other managers can choose different paths. A client associated to the AP may reach host services exposed on the LAN. Review listening sockets, Docker publishing and UFW policy separately. Nexus does not flush firewall rules or restart the system-wide network manager. Shared mode lets NetworkManager manage its own NAT, DHCP and DNS.

Report sensitive findings privately to the repository owner. Provide the affected version, minimal synthetic reproduction and expected impact. Withhold private network details.
