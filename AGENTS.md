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
11. Validate the proposed installation with the saved-state schema before reporting preview success or requesting confirmation. Test an AP SSID that matches the home station in both paths.
12. Return a nonzero exit code for a declined destructive confirmation. Test that cancellation leaves state intact and never calls cleanup or restore. Previews must remain noninteractive.
13. Check inherited CLI options against the final subcommand before elevation. Reject --json on text-only operations without invoking their handlers. Test flags before and after nested command groups.
14. Diagnose the current WAN using a fresh snapshot, its selected enabled profile and the live route. Distinguish unknown health from failed probes. A saved interface name alone cannot prove failover health.
15. Validate nested Tailscale status fields at the adapter boundary before indexing, parsing addresses or formatting peers. Allow absent and null fields during login. Test scalar and wrong-container inputs.
16. Use one terminal cell-width calculation for clipping, measuring and padding. Nonspacing marks consume no columns. Test decomposed accents, Persian diacritics and wide glyphs inside real dashboard rows.
17. Treat a NetworkManager profile change as a new traffic sample even when the interface name and kernel index persist. Clear affected charts and rate baselines while retaining unrelated interfaces and raw totals.
18. Bound individual ping subprocesses as well as their ICMP waits. Isolate target and gateway timeouts so other replies survive the round. Keep missing-tool errors visible.
19. Preserve WAN measurement history across unrelated configuration changes. Track profile identity, interface, SSID, targets and sampling interval. Test an edit between two missed rounds and a change that affects only one link.
20. On a failed station replacement, recheck the active UUID even if cleanup raises. Restore the former profile and channel when the station is free. Test a timeout after detach and a concurrent third-party connection.
