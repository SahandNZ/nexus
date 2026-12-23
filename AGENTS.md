# Working on Nexus

Read [CONTRIBUTING.md](CONTRIBUTING.md) before changing the router. Reproduce a failure with synthetic data, search all consumers and sibling commands for the same assumption, then fix it and rerun the affected tests. Keep host networking and credentials out of tests. Set fixture permissions explicitly and scope privilege mocks to the code being tested. Run the full suite and quality checks before handoff.

## Regression rules

1. Compare validated AP settings before prompting or reconnecting. Repeating the current SSID, channel or gateway must preserve the key and clients, including in previews. Test explicit rotation and restart separately.
2. Read identity, mode and credentials from their exact NetworkManager sections. Reject duplicate or foreign identities before showing, rewriting, deleting or restoring a keyfile. Keep parse diagnostics free of secrets.
3. Verify the live AP gateway including its prefix before accepting activation or reading DHCP leases. Test an identical host address on a different subnet mask. Preserve the public list of bare IPv4 addresses.
4. Treat the health file as a versioned input. Validate timestamps, probe addresses and nested fields used by text, graph and JSON views before publishing a snapshot. Exercise partial, non-finite and wrong-type records with a valid timestamp.
5. Allow the route-only SSH exception only for a fresh, connected AP and a verified direct return path. Test disconnected, expired and future-dated snapshots alongside the healthy case. Keep the check before sudo.
6. Use numeric WAN priority for preference changes. A deterministic name tie-break must never move a healthy link past hysteresis. Test both current-link orders, similar quality and a real threshold crossing.
7. Respect a fixed AP channel on the shared radio even before the AP starts. Test a stronger incompatible station, a compatible candidate and a disabled AP. Keep independent adapters unconstrained.
8. Roll back AP edits to the observed activation state. An enabled AP may be offline. Simulate a save failure after activation and check that a newly started managed AP is disconnected while a previously running one is restored.
9. Share WAN switch eligibility checks between previews and execution, including busy devices, restoration channels and strict-mode metric conflicts. Repeat route checks after activation. Assert that previews never activate, probe or write.
10. Include provider readback and ownership persistence in the same recovery path after a successful VPN route write. Verify the device and routes before committing or restoring. Test failed readback in both directions, identity changes and concurrent edits.
