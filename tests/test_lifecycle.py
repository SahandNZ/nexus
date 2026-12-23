import io
import sys

from support import Isolated, uid

from nexus import cli
from nexus.core import state
from nexus.installation import installer as install
from nexus.installation import migration
from nexus.network import profiles
from nexus.system import AP, MOBILE


class LifecycleTests(Isolated):
    def setUp(self):
        super().setUp()
        self.args = cli.parser().parse_args(["install", "--migrate", "--mobile", ""])
        self.plan = dict(
            temporary=None,
            primary_label="Nexus-Primary",
            primary_id=uid(1),
            primary="wlan0",
            old_name="Lab",
            ssid="Nexus",
            gateway=self.c.ap.gateway,
            nxap0=uid(3),
            ap_label="Nexus-AP",
            mobile_label="Nexus-Mobile",
            legacy={"nexus-wifi.service": dict(enabled=True, running=True)},
        )
        self.calls = []
        self.fail = False
        self.bin = self.tmp / "bin"
        self.bin.touch()
        self.bin.chmod(0o755)
        self.mock("sys.argv", [str(self.bin)])
        self.mock("sys.stdin.isatty", return_value=True)
        self.mock("builtins.input", return_value="INSTALL")
        self.mock("getpass.getpass", return_value="test-only")
        self.mock("sys.stdout", new_callable=io.StringIO)
        self.mock("sys.stderr", new_callable=io.StringIO)
        for field, val in dict(
            DIR=self.tmp / "conf",
            STATE=self.tmp / "conf/state.json",
            UNIT=self.tmp / "nexus-router.service",
            BIN=self.bin,
            plan=lambda args: self.plan,
        ).items():
            self.mock("nexus.installation.installer." + field, val)
        for mod in (
            "installation.installer",
            "installation.migration",
            "network.profiles",
        ):
            self.mock("nexus." + mod + ".run", side_effect=self.run_command)
            self.mock(
                "nexus." + mod + ".maybe",
                side_effect=lambda *a: a[-1]
                if a[2] == "connection.uuid"
                else "active"
                if "is-active" in a
                else "Nexus-Primary",
            )
        self.mock(
            "nexus.installation.installer.active",
            side_effect=lambda dev: uid(3) if dev == AP else uid(1),
        )

    def run_command(self, *args):
        self.calls.append(args)
        if args == ("systemctl", "cat", "nexus-wifi.service"):
            return "[Service]\nExecStart=/bin/bash /etc/nexus-wifi/nexus.sh"
        if self.fail and "enable" in args and "nexus-router.service" in args:
            raise RuntimeError("simulated systemd failure")
        if "connection.uuid" in args:
            return args[-1]
        return ""

    def check_restore(self):
        self.assertFalse(install.UNIT.exists())
        self.assertFalse(install.STATE.exists())
        self.assertFalse(profiles.path(uid(3)).exists())
        self.assertIn(("systemctl", "start", "nexus-wifi.service"), self.calls)
        self.assertIn(
            ("nmcli", "con", "modify", "uuid", uid(1), "connection.id", "Lab"),
            self.calls,
        )
        self.assertFalse(any("test-only" in str(x) for x in self.calls))

    def test_cancelled_router_uninstall_fails_without_restoring(self):
        self.mock("builtins.input", return_value="no")
        restore = self.mock("nexus.installation.installer.restore")
        with self.assertRaisesRegex(RuntimeError, "Cancelled"):
            install.uninstall(False)
        restore.assert_not_called()
        self.assertEqual(state.read(), self.st)

    def test_install_and_restore(self):
        install.install(self.args)
        self.assertEqual(install.STATE.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("test-only", install.STATE.read_text())
        self.assertEqual(profiles.path(uid(3)).stat().st_mode & 0o777, 0o600)
        self.assertIn(("systemctl", "enable", "--now", install.UNIT.name), self.calls)
        install.restore(state.read(install.STATE))
        self.check_restore()

    def test_prompted_phone_uses_validated_profile_id(self):
        self.plan["fallback"] = 6
        self.args.mobile = None
        self.mock("builtins.input", side_effect=["Lab-Phone", "INSTALL"])
        self.mock("nexus.installation.installer.scan", return_value={})
        self.mock("nexus.installation.installer.capability", return_value=True)
        install.install(self.args)
        saved = state.read(install.STATE)
        mobile = saved.config.uplinks["mobile"]
        self.assertEqual(mobile.ssid, "Lab-Phone")
        self.assertIn("uuid=" + mobile.uuid, profiles.path(mobile.uuid).read_text())
        install.restore(saved)
        self.assertFalse(profiles.path(mobile.uuid).exists())
        self.check_restore()

    def test_rollback(self):
        self.fail = True
        with self.assertRaisesRegex(RuntimeError, "simulated"):
            install.install(self.args)
        self.check_restore()

    def test_migration_never_deletes_when_nm_cannot_confirm_idle(self):
        idx = self.tmp / "idx"
        idx.write_text("4")
        self.mock("nexus.installation.migration.index", return_value=idx)
        self.mock("nexus.installation.migration.radio_id", return_value="phy1")
        self.mock("nexus.installation.migration.active", side_effect=[uid(4), ""])

        def command(*args):
            if "GENERAL.CON-UUID" in args:
                raise RuntimeError("NM unavailable")
            self.calls.append(args)

        self.mock("nexus.installation.migration.run", side_effect=command)
        with self.assertRaisesRegex(RuntimeError, "NM unavailable"):
            migration.remove_station("wlan0", uid(4))
        self.assertNotIn(("iw", "dev", MOBILE, "del"), self.calls)

    def test_migrate_temporary(self):
        self.plan["temporary"] = uid(4)
        idx = self.tmp / "index"
        idx.write_text("4")
        self.mock("nexus.installation.migration.index", return_value=idx)
        self.mock("nexus.installation.migration.radio_id", return_value="phy1")
        self.mock("nexus.installation.migration.active", side_effect=[uid(4), "--"])
        install.install(self.args)
        self.assertIn(("nmcli", "dev", "disconnect", MOBILE), self.calls)
        install.restore(state.read(install.STATE))
        self.check_restore()

    def test_setup_rejects_conflicting_home_before_confirmation(self):
        self.plan["home_ssid"] = self.plan["ssid"]
        prompt = self.mock("builtins.input", return_value="INSTALL")
        for dry in (True, False):
            self.args.dry_run = dry
            with (
                self.subTest(dry=dry),
                self.assertRaisesRegex(RuntimeError, "home SSIDs"),
            ):
                install.install(self.args)
        prompt.assert_not_called()
        self.assertFalse(install.DIR.exists())
        self.assertFalse(self.calls)

    def test_dry_run(self):
        self.args.dry_run = True
        install.install(self.args)
        self.assertFalse(self.calls)
        self.assertFalse(install.DIR.exists())

    def test_preview_checks_channel_and_case_without_requiring_hotspot(self):
        self.args.dry_run = True
        self.plan["fallback"] = 6
        self.mock(
            "nexus.installation.installer.scan",
            return_value={"Phone": [(("bg", 6), 75)], "Other": [(("bg", 11), 60)]},
        )
        for name, expected in (
            ("Phone", "primary channel (6)"),
            ("phone", "case-sensitive"),
            ("Other", "channel mismatch"),
            ("Unknown", "absent"),
        ):
            self.args.mobile = name
            sys.stdout.seek(0)
            sys.stdout.truncate()
            install.install(self.args)
            self.assertIn(expected, sys.stdout.getvalue())
        self.assertFalse(self.calls)
        self.assertFalse(install.DIR.exists())

    def test_unsafe_executable(self):
        self.bin.chmod(0o777)
        with self.assertRaisesRegex(RuntimeError, "Unsafe"):
            install.install(self.args)
        self.assertFalse(self.calls)

    def test_timeout_restores(self):
        self.mock("nexus.installation.installer.active", return_value=uid(1))
        self.mock("time.sleep")
        with self.assertRaisesRegex(RuntimeError, "did not start"):
            install.install(self.args)
        self.check_restore()

    def test_choose_unoccupied_lan(self):
        routes = [dict(dst="10.42.0.0/23", dev="docker0")]
        self.assertEqual(install.choose_gateway(None, routes), "10.42.2.1/24")
        with self.assertRaisesRegex(RuntimeError, "overlaps"):
            install.choose_gateway("10.42.1.1/24", routes)

    def test_reuse_legacy_subnet(self):
        routes = [dict(dst="10.84.0.0/24", dev=AP, prefsrc="10.84.0.10")]
        self.assertEqual(install.choose_gateway(None, routes, True), "10.84.0.10/24")

    def test_legacy_identity_requires_the_actual_start_command(self):
        self.mock(
            "nexus.installation.migration.maybe",
            side_effect=lambda *args: "active"
            if args[-1] == "nexus-wan.service" and args[1] == "is-active"
            else "",
        )
        cat = self.mock("nexus.installation.migration.run")
        expected = "/etc/nexus-wan/wan.py"
        good = "ExecStart=/usr/bin/python3 " + expected
        for body in (
            "# " + good,
            good + ".old",
            "ExecStart=/bin/echo " + expected,
            good + "\nExecStart=\nExecStart=/bin/false",
        ):
            cat.return_value = "[Service]\n" + body
            with (
                self.subTest(body=body),
                self.assertRaisesRegex(RuntimeError, "Unknown legacy"),
            ):
                migration.legacy_state()
        cat.return_value = "[Service]\n" + good
        self.assertTrue(migration.legacy_state()["nexus-wan.service"]["running"])
