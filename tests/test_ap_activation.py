"""AP activation must use the saved password even with a legacy runtime profile."""

from support import Isolated

from nexus.network import interfaces, profiles


class ActivationTests(Isolated):
    def setUp(self):
        super().setUp()
        self.ap = self.c.ap
        self.key(self.ap)
        self.file = profiles.path(self.ap.uuid)
        self.runtime = self.tmp / "run"
        self.runtime.mkdir(mode=0o700)
        self.shadow = self.runtime / "Lab.nmconnection"
        self.mock("nexus.network.profiles.RUNTIME_KEYS", self.runtime)
        self.selected = self.file
        self.nm = self.mock("nexus.network.profiles.run", side_effect=self.command)

    def command(self, *args):
        if "UUID,FILENAME" in args:
            return f"{self.ap.uuid}:{self.selected}"
        if "connection.uuid" in args:
            return self.ap.uuid
        if args[:3] == ("nmcli", "con", "load"):
            return ""
        self.fail("Unexpected profile command")

    def legacy(self):
        self.selected = self.shadow
        self.shadow.write_text(
            profiles.text_for(self.ap, "Lab", "old-fixture")
            + "\n[.nmmeta]\nshadowed-storage=/etc/NetworkManager/system-connections/fixture\n"
        )
        self.shadow.chmod(0o600)

    def test_activation_uses_saved_key_and_station_channel(self):
        self.legacy()
        self.mock("nexus.network.interfaces.active", side_effect=["", "", self.ap.uuid])
        self.mock("nexus.network.interfaces.maybe", return_value=self.ap.uuid)
        self.mock("nexus.network.interfaces.prepare")
        self.mock("nexus.network.interfaces.channel", return_value=("a", 36))
        up = self.mock("nexus.network.interfaces.run")
        interfaces.activate(self.c, self.ap, ("a", 36))
        up.assert_called_once_with(
            "nmcli",
            "-w",
            "30",
            "con",
            "up",
            "uuid",
            self.ap.uuid,
            "ifname",
            self.ap.interface,
        )
        self.assertEqual(self.ap.channel, 6)
        for path in [self.shadow, self.file]:
            content = path.read_text()
            self.assertIn("band=a\nchannel=36\n", content)
            self.assertIn("psk=test-only\n", content)
            self.assertNotIn("old-fixture", content)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertIn("[.nmmeta]", self.shadow.read_text())
        self.assertNotIn("test-only", str(self.nm.call_args_list))

    def test_no_runtime_copy_created(self):
        with profiles.prepared_ap(self.ap, ("bg", 11)):
            self.assertIn("band=bg\nchannel=11\n", self.file.read_text())
        self.assertFalse(self.shadow.exists())

    def test_failed_activation_restores_both_files(self):
        self.legacy()
        original = [f.read_bytes() for f in (self.file, self.shadow)]
        with self.assertRaisesRegex(RuntimeError, "activation failed"):
            with profiles.prepared_ap(self.ap, ("bg", 11)):
                raise RuntimeError("activation failed")
        self.assertEqual([f.read_bytes() for f in (self.file, self.shadow)], original)

    def test_refuses_foreign_runtime_profile(self):
        self.legacy()
        self.shadow.write_text(
            self.shadow.read_text().replace("mode=ap", "mode=infrastructure")
        )
        before = self.shadow.read_bytes()
        with self.assertRaisesRegex(RuntimeError, "unrelated"):
            with profiles.prepared_ap(self.ap, ("bg", 11)):
                self.fail("unexpected activation")
        self.assertEqual(self.shadow.read_bytes(), before)
