import json
from dataclasses import asdict

from support import Isolated, Routes, uid

from nexus import system
from nexus.core import state
from nexus.core.config import Config, Link, State
from nexus.network import profiles, routing
from nexus.services import settings, uplinks


class ConfigTests(Isolated):
    def test_legacy(self):
        legacy = dict(
            primary="wlan0",
            primary_id=uid(1),
            old_name="Lab",
            primary_label="Nexus-Primary",
            nxap0=uid(3),
            nxwan0=uid(2),
            phone="Phone",
            ssid="LabAP",
            fallback=6,
            legacy={},
        )
        st = State.parse(legacy)
        self.assertEqual(st.config.uplinks["mobile"].uuid, uid(2))
        self.assertEqual(st.config.primary.interface, "wlan0")
        self.assertFalse(st.config.release_p2p)

    def test_invalid_values(self):
        for k, v in [
            ("monitoring.interval", "true"),
            ("monitoring.interval", "0"),
            ("monitoring.window", "-1"),
            ("monitoring.targets", '["192.0.2.1"]'),
            ("monitoring.targets", '["bad","bad"]'),
            ("routing.mode", "manual"),
            ("routing.switch_threshold", "NaN"),
            ("ap.ssid", "bad\n"),
            ("ap.gateway", "192.0.2.0/24"),
            ("ap.channel", "999"),
            ("release_p2p", "1"),
            ("uplinks.home.uuid", "1"),
        ]:
            with self.subTest(k=k, v=v), self.assertRaises((RuntimeError, ValueError)):
                settings.update(k, v)
            self.assertEqual(state.read(), self.st)

    def test_invalid_edit_keeps_in_memory_config_usable(self):
        before = asdict(self.c)
        for key, value in (
            ("ap.channel", "99"),
            ("log_level", "BAD"),
            ("routing.switch_threshold", "NaN"),
            ("monitoring.targets", '["bad", "bad"]'),
        ):
            with self.subTest(key=key):
                with self.assertRaises((RuntimeError, ValueError)):
                    self.c.update(key, value)
                self.assertEqual(asdict(self.c), before)
        self.c.update("monitoring.interval", "30")
        self.assertEqual(self.c.monitoring.interval, 30)

    def test_equivalent_netmask_is_canonical_in_state_and_profile(self):
        dotted = "10.42.0.1/255.255.255.0"
        data = asdict(self.st)
        data["config"]["ap"]["gateway"] = dotted
        ap = State.parse(data).config.ap
        self.assertEqual(ap.gateway, "10.42.0.1/24")
        self.assertIn(
            "address1=10.42.0.1/24\n", profiles.text_for(ap, "Lab", "test-only")
        )
        self.assertIn("unchanged", settings.update("ap.gateway", dotted))

    def test_atomic_and_lock(self):
        with state.locked(self.st) as st:
            st.config.update("monitoring.interval", "10")
            state.save(st)
        self.assertEqual(settings.show("monitoring.interval"), 10)
        with self.assertRaisesRegex(RuntimeError, "changed"), state.locked(self.st):
            self.fail("stale snapshot accepted")

    def test_atomic_failure(self):
        self.mock("pathlib.Path.replace", side_effect=OSError("no space"))
        with self.assertRaises(OSError):
            settings.update("monitoring.interval", "10")
        self.assertEqual(state.read(), self.st)
        self.assertEqual(list(self.tmp.iterdir()), [state.STATE])

    def test_symlink_refusal(self):
        fake = self.tmp / "unsafe"
        fake.symlink_to(state.STATE)
        with self.assertRaises(RuntimeError):
            system.write(fake, "bad")
        with self.assertRaises(RuntimeError):
            state.read(fake)
        self.assertEqual(state.read(), self.st)

    def test_unknown_schema(self):
        for bad in (
            {"password": "private"},
            {"ap": {"interface": "../test"}},
            {"uplinks": {}},
        ):
            with self.assertRaises(RuntimeError):
                Config.parse(asdict(self.c) | bad)

    def test_secret_does_not_escape(self):
        secret = "private-value"
        self.mock("nexus.network.profiles.password", return_value=secret)
        cmd = self.mock(
            "nexus.network.profiles.run",
            side_effect=lambda *a: a[-1] if "connection.uuid" in a else "",
        )
        self.mock("nexus.network.profiles.maybe", return_value="")
        uplinks.add("lab", "wifi", "auto", "Lab2", 200, True, True)
        f = profiles.path(state.read().config.get_link("lab").uuid)
        self.assertNotIn(
            secret, str(cmd.call_args_list) + state.STATE.read_text() + f.read_text()
        )
        self.assertNotIn("psk", json.dumps(settings.show()))
        self.assertEqual(f.stat().st_mode & 0o777, 0o600)

    def test_reapplying_radio_values_preserves_credentials_and_clients(self):
        prompt = self.mock("nexus.network.profiles.new_ap_password")
        for key, value in (
            ("ap.ssid", self.c.ap.ssid),
            ("ap.channel", "6"),
            ("ap.gateway", self.c.ap.gateway),
        ):
            for dry in (True, False):
                with self.subTest(key=key, dry=dry):
                    self.assertIn("unchanged", settings.update(key, value, dry_run=dry))
        prompt.assert_not_called()

    def test_ap_rollback(self):
        self.key(self.c.ap)
        f = profiles.path(self.c.ap.uuid)
        original = f.read_bytes()
        self.mock("nexus.network.profiles.password", return_value="new-secret")
        self.mock("nexus.network.profiles.run", return_value=uid(3))
        self.mock("nexus.services.settings.active", return_value=uid(3))
        self.mock("nexus.services.settings.running", return_value=True)
        recover = self.mock(
            "nexus.services.settings.reconcile_ap",
            side_effect=[RuntimeError("start failed"), None],
        )
        with self.assertRaisesRegex(RuntimeError, "start failed"):
            settings.update("ap.ssid", "NewAP")
        self.assertEqual(recover.call_count, 2)
        self.assertEqual(f.read_bytes(), original)
        self.assertEqual(state.read(), self.st)

    def test_save_failure_after_starting_an_offline_ap(self):
        self.mock("nexus.services.settings.running", return_value=True)
        self.mock("nexus.services.settings.active", side_effect=["", self.c.ap.uuid])
        reconcile = self.mock("nexus.services.settings.reconcile_ap")
        disconnect = self.mock("nexus.services.settings.disconnect")
        self.mock("nexus.core.state.save", side_effect=OSError("disk full"))
        with self.assertRaisesRegex(OSError, "disk full"):
            settings.update("ap.channel", "11")
        self.assertEqual(state.read(), self.st)
        self.assertEqual(reconcile.call_count, 1)
        disconnect.assert_called_once()

    def test_password_rotation(self):
        self.key(self.c.ap)
        self.mock("nexus.network.profiles.password", return_value="rotated-value")
        self.mock("nexus.network.profiles.run", return_value=uid(3))
        self.mock("nexus.services.settings.active", return_value=uid(3))
        self.mock("nexus.services.settings.running", return_value=True)
        restart = self.mock("nexus.services.settings.reconcile_ap")
        settings.update(rotate=True)
        restart.assert_called_once()
        self.assertIn(
            "psk=rotated-value",
            profiles.path(uid(3)).read_text(),
        )
        self.assertNotIn("rotated-value", state.STATE.read_text())


class ProfileTests(Routes):
    def test_disable_inactive_profile_preserves_shared_station_route(self):
        self.c.uplinks["spare"] = Link(uid(4), "nxwan0", "Spare")
        state.save(self.st)
        self.mock("nexus.services.uplinks.running", return_value=True)
        routing.apply(self.c, self.c.uplinks["mobile"])
        before = routing.owned(self.rr)
        self.assertIsNotNone(before)
        uplinks.edit("spare", enabled=False)
        self.assertEqual(routing.owned(self.rr), before)
        self.assertFalse(state.read().config.uplinks["spare"].enabled)

    def test_independent_adapter_requires_both_known_radio_ids(self):
        from nexus.network import interfaces

        radios = self.mock("nexus.network.wireless.radio_id")
        self.mock("nexus.network.interfaces.available", return_value=[(("bg", 1), 40)])
        for primary in (None, "phy1", "phy2"):
            radios.side_effect = {"wlan0": primary, "wlan1": "phy1"}.get
            actions = [
                lambda: uplinks.add(
                    "lab", "wifi", "wlan1", "Lab2", 200, True, False, dry_run=True
                ),
                lambda: uplinks.edit("mobile", interface="wlan1", dry_run=True),
                lambda: interfaces.connection_radio(
                    self.c, Link(uid(5), "wlan1", "Lab2"), {}
                ),
            ]
            for action in actions:
                with self.subTest(primary=primary, action=action):
                    if primary == "phy2":
                        action()
                    else:
                        with self.assertRaisesRegex(RuntimeError, "independent"):
                            action()

    def test_external_protection(self):
        with self.assertRaises(RuntimeError):
            uplinks.edit("home", remove=True)
        with self.assertRaises(RuntimeError):
            uplinks.edit("home", ssid="other")
        self.assertEqual(state.read(), self.st)

    def test_edit(self):
        uplinks.edit("mobile", priority=12)
        self.assertEqual(settings.show("uplinks.mobile.priority"), 12)

    def test_remove_inactive(self):
        self.key(self.c.uplinks["mobile"])
        self.devices.pop("nxwan0")
        self.mock("nexus.services.uplinks.running", return_value=True)
        self.mock("nexus.network.profiles.maybe", return_value=uid(2))
        delete = self.mock("nexus.network.profiles.run")
        uplinks.edit("mobile", remove=True)
        delete.assert_called_once_with("nmcli", "con", "delete", "uuid", uid(2))
        self.assertNotIn("mobile", state.read().config.uplinks)

    def test_disable_pinned(self):
        self.c.routing.mode = "manual"
        self.c.routing.manual = "mobile"
        state.save(self.st)
        with self.assertRaisesRegex(RuntimeError, "auto"):
            uplinks.edit("mobile", enabled=False)

    def test_active_wan_edit_reinstates_preference_with_new_dhcp_gateway(self):
        mobile = self.c.uplinks["mobile"]
        self.key(mobile)
        self.c.routing.mode, self.c.routing.manual = "manual", "mobile"
        state.save(self.st)
        self.mock("nexus.services.uplinks.running", return_value=True)
        self.mock("nexus.services.uplinks.channel", return_value=("bg", 6))
        self.mock("nexus.network.profiles.run", return_value=mobile.uuid)
        routing.apply(self.c, mobile)

        def detach(*args):
            self.devices.pop(mobile.interface)
            self.rr[:] = [row for row in self.rr if row["dev"] != mobile.interface]

        def attach(*args):
            self.devices[mobile.interface] = mobile.uuid
            self.rr.append(
                dict(dev=mobile.interface, gateway="198.51.100.99", metric=900)
            )

        self.mock("nexus.services.uplinks.disconnect", side_effect=detach)
        self.mock("nexus.services.switching.activate", side_effect=attach)
        uplinks.edit("mobile", metered=False)
        self.assertEqual(routing.selected(self.c), "mobile")
        self.assertEqual(
            routing.owned(self.rr), dict(dev=mobile.interface, gateway="198.51.100.99")
        )
        self.assertFalse(state.read().config.uplinks["mobile"].metered)

    def test_bad_credential_edit_restores_working_profile(self):
        from nexus.network import profiles

        self.key(self.c.uplinks["mobile"])
        key = profiles.path(uid(2))
        before = key.read_bytes()
        self.mock("nexus.services.uplinks.running", return_value=True)
        self.mock("nexus.services.uplinks.channel", return_value=("bg", 6))
        self.mock("nexus.network.profiles.password", return_value="invalid-secret")
        self.mock("nexus.network.profiles.run", return_value=uid(2))
        self.mock(
            "nexus.services.uplinks.disconnect",
            side_effect=lambda *a: self.devices.pop("nxwan0"),
        )
        self.mock(
            "nexus.services.switching.activate",
            side_effect=RuntimeError("authentication failed"),
        )
        self.mock("nexus.services.switching.disconnect")
        restored = self.mock("nexus.services.uplinks.activate")
        with self.assertRaisesRegex(RuntimeError, "authentication"):
            uplinks.edit("mobile", rotate=True)
        restored.assert_called_once()
        self.assertEqual(state.read(), self.st)
        self.assertEqual(key.read_bytes(), before)

    def test_remove_stale_profile(self):
        self.devices.pop("nxwan0")
        self.mock("nexus.services.uplinks.running", return_value=True)
        self.mock("nexus.network.profiles.maybe", return_value="")
        uplinks.edit("mobile", remove=True)
        self.assertNotIn("mobile", state.read().config.uplinks)

    def test_external_ethernet(self):
        self.devices["eth1"] = uid(12)
        self.mock("nexus.services.uplinks.maybe", return_value="ethernet")
        self.mock("nexus.services.uplinks.running", return_value=True)
        uplinks.add("ethernet", "ethernet", "eth1", "", 50, True, False)
        self.assertFalse(state.read().config.get_link("ethernet").owned)
        uplinks.edit("ethernet", remove=True)
        self.assertEqual(self.devices["eth1"], uid(12))
