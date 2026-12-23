"""AP passphrases are visible only on explicit interactive requests."""

import contextlib
import io
from unittest.mock import patch

from support import Isolated

from nexus import cli
from nexus.core import state
from nexus.network import profiles
from nexus.services import settings


class APPasswordTests(Isolated):
    def setUp(self):
        super().setUp()
        self.ap = self.c.ap
        self.key(self.ap)
        self.file = profiles.path(self.ap.uuid)

    def test_reset_mismatch_does_not_touch_profile_or_network(self):
        before = self.file.read_bytes()
        prompt = self.mock(
            "nexus.network.profiles.password",
            side_effect=["one-fixture", "two-fixture"],
        )
        with self.assertRaisesRegex(
            RuntimeError, "^Passwords do not match. No changes made.$"
        ):
            settings.update(rotate=True)
        self.assertEqual(prompt.call_count, 2)
        self.assertEqual(self.file.read_bytes(), before)

    def test_reset_show_and_gateway_edit(self):
        secret = " leading \\s\\ =#; trailing "
        prompt = self.mock(
            "nexus.network.profiles.password", side_effect=[secret, secret]
        )
        self.mock("nexus.network.profiles.run", return_value=self.ap.uuid)
        self.mock("nexus.services.settings.active", return_value="")
        self.mock("nexus.services.settings.running", return_value=False)
        settings.update(rotate=True)
        self.assertEqual(prompt.call_count, 2)
        self.assertEqual(profiles.ap_password(self.ap), secret)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(secret, state.STATE.read_text())
        self.ap.gateway = "10.57.0.1/24"
        self.file.write_text(profiles.text_for(self.ap))
        self.assertEqual(profiles.ap_password(self.ap), secret)

    def test_legacy_key_not_displayed(self):
        key = profiles.credential(self.ap.ssid, "fixture-only")
        self.file.write_text(profiles.render(self.ap, "Lab", key))
        with self.assertRaisesRegex(
            RuntimeError, "nexus router ap password reset"
        ) as error:
            profiles.ap_password(self.ap)
        self.assertNotIn(key, str(error.exception))
        self.assertIn("psk=" + key, profiles.text_for(self.ap))

    def test_reject_foreign_or_exposed_profile(self):
        self.file.chmod(0o644)
        with self.assertRaisesRegex(RuntimeError, "Unsafe"):
            profiles.ap_password(self.ap)
        self.file.chmod(0o600)
        self.file.write_text(
            self.file.read_text().replace("mode=ap", "mode=infrastructure")
        )
        with self.assertRaisesRegex(RuntimeError, "Unexpected AP"):
            profiles.ap_password(self.ap)

    def test_only_explicit_interactive_show_prints_secret(self):
        args = cli.parser().parse_args(["ap", "password", "show"])
        self.assertTrue(args.privileged)
        self.assertIsNone(args.risk)
        for stdin, stdout in [(True, False), (False, True), (True, True)]:
            with (
                contextlib.redirect_stdout(io.StringIO()) as out,
                patch("sys.stdin.isatty", return_value=stdin),
                patch.object(out, "isatty", return_value=stdout),
            ):
                if stdin and stdout:
                    args.handler(args)
                    self.assertEqual(out.getvalue(), "test-only\n")
                else:
                    with self.assertRaisesRegex(RuntimeError, "interactive terminal"):
                        args.handler(args)
                    self.assertEqual(out.getvalue(), "")

    def test_action_required_and_no_password_argument(self):
        with contextlib.redirect_stderr(io.StringIO()):
            for tail in [[], ["show", "--json"], ["reset", "fixture-only"]]:
                with self.assertRaises(SystemExit):
                    cli.parser().parse_args(["ap", "password", *tail])

    def test_profile_identity_must_come_from_connection_section(self):
        text = self.file.read_text()
        uuid = "uuid=" + self.ap.uuid
        for wrong in ("other-" + uuid, "[metadata]\n" + uuid, uuid + "\n" + uuid):
            with self.subTest(wrong=wrong):
                self.file.write_text(text.replace(uuid, wrong))
                for action in (profiles.ap_password, profiles.text_for):
                    with self.assertRaises(RuntimeError):
                        action(self.ap)
                with self.assertRaises(RuntimeError):
                    profiles.delete(self.ap.uuid)
                with (
                    self.assertRaises(RuntimeError),
                    profiles.change(self.ap.uuid, text),
                ):
                    self.fail("accepted mismatched profile")
                self.assertEqual(self.file.read_text(), text.replace(uuid, wrong))
