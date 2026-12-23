from collections import deque

from support import Isolated, Routes, uid

from nexus import router
from nexus.core import state
from nexus.core.config import Link
from nexus.network import routing
from nexus.services import failover, switching


class SwitchingTests(Routes):
    def test_manual_and_reboot(self):
        switching.switch("mobile", True)
        c = state.read().config
        self.assertEqual(c.routing.manual, "mobile")
        self.assertTrue(c.routing.strict)
        self.assertEqual(routing.selected(c), "mobile")
        self.assertEqual(routing.owned(self.rr)["gateway"], "198.51.100.1")
        self.assertEqual(
            failover.choose(c, {"home": [[2]], "mobile": [[70]]}, "home")[0], "mobile"
        )
        self.assertEqual(self.rr[1]["metric"], 20900)

    def test_dynamic_gateway(self):
        switching.switch("mobile")
        self.rr[1]["gateway"] = "198.51.100.20"
        routing.apply(self.c, self.c.uplinks["mobile"])
        self.assertEqual(routing.lookup("test")["gateway"], "198.51.100.20")

    def test_auto(self):
        switching.switch("mobile")
        self.pings.return_value = {"home": ([1, 2], 1), "mobile": ([2, 3], 2)}
        switching.auto()
        self.assertEqual(state.read().config.routing.mode, "auto")
        self.assertEqual(state.read().config.routing.manual, "")

    def test_validation(self):
        self.c.uplinks["mobile"].enabled = False
        state.save(self.st)
        for n in ("other", "mobile"):
            with self.assertRaises(RuntimeError):
                switching.switch(n)
        self.cmd.assert_not_called()

    def test_unhealthy(self):
        self.pings.return_value = {"mobile": ([None, None], 3)}
        with self.assertRaisesRegex(RuntimeError, "internet"):
            switching.switch("mobile")
        self.cmd.assert_not_called()
        self.assertEqual(state.read(), self.st)

    def test_vpn_during_switch(self):
        self.rr.append(dict(dev="tun0", metric=1))
        with self.assertRaisesRegex(RuntimeError, "VPN"):
            switching.switch("mobile")
        self.cmd.assert_not_called()

    def test_effective_route_failure(self):
        self.mock("nexus.network.routing.lookup", return_value=self.rr[0])
        with self.assertRaisesRegex(RuntimeError, "mismatch"):
            switching.switch("mobile")
        self.assertEqual(len(self.rr), 2)
        self.assertEqual(state.read(), self.st)

    def test_write_failure_restores_route(self):
        switching.switch("mobile")
        self.pings.return_value = {"home": ([3, 4], 1)}
        self.mock("nexus.core.state.save", side_effect=OSError("disk full"))
        with self.assertRaisesRegex(OSError, "disk full"):
            switching.switch("home")
        self.assertEqual(routing.selected(self.c), "mobile")
        self.assertEqual(state.read().config.routing.manual, "mobile")

    def test_unknown_ownership(self):
        self.rr.append(
            dict(dev="nxwan0", metric=77, protocol=177, gateway="198.51.100.4")
        )
        routing.set_route(None)
        self.cmd.assert_not_called()
        self.assertFalse(routing.allowed(self.c, self.rr))

    def test_strict_and_recovery(self):
        routing.apply(self.c, None, block=True)
        self.assertIsNone(routing.selected(self.c))
        routing.apply(self.c, self.c.primary)
        self.assertEqual(routing.selected(self.c), "home")

    def test_preview_checks_station_ownership_before_replacement(self):
        self.rr.pop()
        self.devices["nxwan0"] = uid(99)
        for dry in (True, False):
            with self.subTest(dry=dry), self.assertRaisesRegex(RuntimeError, "busy"):
                switching.switch("mobile", dry_run=dry)
        self.pings.assert_not_called()
        self.cmd.assert_not_called()

    def test_preview_rejects_unenforceable_strict_selection(self):
        self.rr[0]["metric"] = 20
        with self.assertRaisesRegex(RuntimeError, "strict"):
            switching.switch("home", True, dry_run=True)
        self.pings.assert_not_called()
        self.cmd.assert_not_called()

    def test_dry_run(self):
        switching.switch("mobile", dry_run=True)
        self.pings.assert_not_called()
        self.cmd.assert_not_called()
        self.assertEqual(state.read(), self.st)

    def test_cleanup_error_after_disconnect_still_restores_previous_station(self):
        previous = Link(uid(4), "nxwan0", "Other")
        self.c.uplinks["spare"] = previous
        self.devices["nxwan0"] = previous.uuid
        self.mock("nexus.services.switching.channel", return_value=("bg", 11))

        def detach(c, link, remove):
            self.devices.pop(link.interface, None)
            if link.uuid != previous.uuid:
                raise RuntimeError("disconnect timed out")

        self.mock("nexus.services.switching.disconnect", side_effect=detach)

        def attach(c, link, radio):
            self.devices[link.interface] = link.uuid

        activate = self.mock("nexus.services.switching.activate", side_effect=attach)
        with self.assertRaisesRegex(RuntimeError, "disconnect timed out"):
            with switching.connect(self.c, self.c.uplinks["mobile"], {}, replace=True):
                raise RuntimeError("probe failed")
        self.assertEqual(self.devices.get("nxwan0"), previous.uuid)
        self.assertEqual(activate.call_args.args[2], ("bg", 11))

    def test_rollback_preserves_a_new_external_station(self):
        previous = Link(uid(4), "nxwan0", "Other")
        self.c.uplinks["spare"] = previous
        self.devices["nxwan0"] = previous.uuid
        self.mock("nexus.services.switching.channel", return_value=("bg", 11))
        self.mock("nexus.services.switching.disconnect")
        activate = self.mock("nexus.services.switching.activate")
        with self.assertRaisesRegex(RuntimeError, "probe failed"):
            with switching.connect(self.c, self.c.uplinks["mobile"], {}, replace=True):
                self.devices["nxwan0"] = uid(5)
                raise RuntimeError("probe failed")
        activate.assert_called_once()
        self.assertEqual(self.devices["nxwan0"], uid(5))

    def test_switch_auth_failure_reactivates_previous_station(self):
        previous = Link(uid(4), "nxwan0", "Other")
        self.c.uplinks["backup"] = previous
        self.devices["nxwan0"] = uid(4)
        state.save(self.st)
        self.mock("nexus.services.switching.channel", return_value=("bg", 6))
        self.mock("nexus.services.switching.disconnect")
        activate = self.mock(
            "nexus.services.switching.activate",
            side_effect=[RuntimeError("authentication"), None],
        )
        with self.assertRaisesRegex(RuntimeError, "authentication"):
            switching.switch("mobile")
        self.assertEqual(activate.call_args.args[1], previous)
        self.cmd.assert_not_called()

    def test_daemon_rolls_forward_to_manual(self):
        switching.switch("mobile")
        routing.set_route(None)
        self.mock("nexus.router.reconcile")
        self.mock(
            "nexus.router.measure",
            return_value={"home": ([2, 3], 1), "mobile": ([20, 25], 2)},
        )
        self.mock("nexus.router.describe", return_value={})
        self.mock("nexus.router.access_point.status", return_value={})
        worker = router.Monitor()
        report = worker.tick(state.read().config, 1)
        self.assertEqual(report["active"], "mobile")
        self.assertEqual(report["last_failover"], "manual selection")


class SelectionTests(Isolated):
    def test_equal_priority_uses_hysteresis_in_both_directions(self):
        self.c.uplinks["mobile"].priority = self.c.primary.priority
        for current, other in (("mobile", "home"), ("home", "mobile")):
            for latency in (96, 100, 104):
                with self.subTest(current=current, latency=latency):
                    hist = {current: [[100]] * 7, other: [[latency]] * 7}
                    self.assertEqual(failover.choose(self.c, hist, current)[0], current)
            hist[other] = [[79]] * 7
            self.assertEqual(failover.choose(self.c, hist, current)[0], other)

    def test_hysteresis(self):
        hist = {"home": deque([[100]] * 7), "mobile": deque([[81]] * 7)}
        self.assertEqual(failover.choose(self.c, hist, "home")[0], "home")
        hist["mobile"] = [[79]] * 7
        self.assertEqual(failover.choose(self.c, hist, "home")[0], "mobile")
        hist["home"] = [[80]] * 7
        self.assertEqual(failover.choose(self.c, hist, "mobile")[0], "home")

    def test_manual_emergency_and_strict(self):
        r = self.c.routing
        r.mode = "manual"
        r.manual = "mobile"
        hist = {"home": [[2, None]], "mobile": [[None, None]]}
        self.assertEqual(failover.choose(self.c, hist, "mobile")[0], "mobile")
        hist["mobile"].append([None, None])
        self.assertEqual(failover.choose(self.c, hist, "mobile")[0], "home")
        r.strict = True
        self.assertIsNone(failover.choose(self.c, hist, "home")[0])
        hist["mobile"].append([120, None])
        self.assertEqual(failover.choose(self.c, hist, "home")[0], "mobile")

    def test_metered_penalty(self):
        hist = {"home": [[30, 30]] * 7, "mobile": [[14, 11]] * 7}
        self.c.routing.metered_penalty = 30
        self.assertEqual(failover.choose(self.c, hist, "home")[0], "home")
        hist["home"] = [[None, None]] * 2
        self.assertEqual(failover.choose(self.c, hist, "home")[0], "mobile")

    def test_window_tracks_seconds(self):
        self.assertEqual(failover.window(self.c), 7)
        self.c.monitoring.interval = 10
        self.assertEqual(failover.window(self.c), 4)


class OwnershipTests(Routes):
    def test_route_ownership(self):
        switching.switch("mobile")
        row = self.rr[-1]
        self.assertTrue(routing.owned([row]))
        for conflict in (
            dict(dev="eth0"),
            dict(gateway="192.0.2.55"),
            dict(metric=900),
            dict(protocol="dhcp"),
        ):
            self.assertIsNone(routing.owned([row | conflict]))

    def test_daemon_retry_reclaims_pinned_profile(self):
        self.c.routing.mode = "manual"
        self.c.routing.manual = "mobile"
        self.devices["nxwan0"] = uid(4)
        self.c.uplinks["backup"] = Link(uid(4), "nxwan0", "Spare")
        self.mock("nexus.router.access_point.reconcile_ap")
        self.mock("nexus.router.measure", return_value={"mobile": ([None, 21], 3)})
        attach = self.mock("nexus.router.connect")
        router.reconcile(self.c, {})
        attach.assert_called_once_with(
            self.c, self.c.uplinks["mobile"], {}, replace=True
        )

    def test_no_internet_retains_current_ap_channel(self):
        from nexus.network import access_point

        self.mock(
            "nexus.network.access_point.active",
            side_effect=lambda dev: uid(3) if dev == "nxap0" else "",
        )
        self.mock("nexus.network.access_point.channel", return_value=("a", 44))
        self.assertEqual(access_point.choose_radio(self.c), ("a", 44))

    def test_auto_clears_pin_with_foreign_default(self):
        switching.switch("mobile")
        self.rr.append(dict(dev="tun0", metric=10))
        self.assertIn("suspended", switching.auto())
        self.assertEqual(state.read().config.routing.mode, "auto")
        self.assertIsNone(routing.owned(self.rr))
        self.assertEqual(self.rr[-1]["dev"], "tun0")

    def test_reject_unenforceable_strict_mode(self):
        self.rr[0]["metric"] = 20
        self.pings.return_value = {"home": ([2, 3], 1)}
        with self.assertRaisesRegex(RuntimeError, "strict"):
            switching.switch("home", True)
        self.assertEqual(state.read(), self.st)
