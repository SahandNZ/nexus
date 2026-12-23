"""Menu paths and maintenance use the same guardrails as scripted invocations."""

import io
import zipfile
from unittest.mock import call, patch

from support import Isolated

from nexus import cli
from nexus.cli import wizard
from nexus.services import maintenance


class WizardTests(Isolated):
    def setUp(self):
        super().setUp()
        self.mock("platform.release", return_value="linux")
        self.output = self.mock("sys.stdout", new_callable=io.StringIO)
        self.mock("sys.stdin.isatty", return_value=True)
        self.mock("sys.stdout.isatty", return_value=True)

    def test_root_and_aliases(self):
        parser = cli.parser()
        help_text = parser.format_help()
        self.assertIn("{router,vpn,system}", help_text)
        self.assertNotIn("    wan ", help_text)
        for old, new in (
            ("install --dry-run", "router setup --dry-run"),
            ("wan switch mobile", "router wan switch mobile"),
            ("lan status", "router lan status"),
            ("ap password reset", "router ap password reset"),
            ("config get ap.gateway", "router config get ap.gateway"),
            ("version", "system version"),
        ):
            a, b = (parser.parse_args(s.split()) for s in (old, new))
            for key in ("handler", "privileged", "risk", "dry_run"):
                self.assertEqual(getattr(a, key), getattr(b, key))

    def test_each_menu_target_parses(self):
        parser = cli.parser()
        with patch("builtins.input", return_value="123"):
            for path, items in wizard.MENU.items():
                for name in items:
                    target = (path + " " + name).strip()
                    if target in wizard.MENU or target == "exit":
                        continue
                    for args in wizard.commands(target):
                        with self.subTest(target=target):
                            self.assertTrue(callable(parser.parse_args(args).handler))

    def test_wsl_hides_router(self):
        with (
            patch("platform.release", return_value="microsoft-standard-WSL2"),
            patch("builtins.input", return_value="dell-wsl"),
        ):
            self.assertNotIn("router", wizard.options(""))
            self.assertEqual(wizard.options("setup"), ["vpn", "back"])
            self.assertEqual(wizard.options("vpn routes"), ["status", "back"])
            self.assertEqual(
                wizard.commands("setup vpn"),
                [["vpn", "setup", "--hostname", "dell-wsl"]],
            )

    def test_sequence(self):
        self.mock("nexus.cli.wizard.header", return_value="host")
        self.mock("builtins.input", return_value="")
        for result in (0, 1):
            with (
                patch.object(
                    wizard, "choose", side_effect=["setup", "both", "back", "quit"]
                ),
                patch.object(wizard, "invoke", return_value=result) as invoke,
            ):
                self.assertEqual(cli.main([]), 0)
                expected = [call(["router", "setup"])]
                if not result:
                    expected.append(call(["vpn", "setup"]))
                self.assertEqual(invoke.call_args_list, expected)

    def test_pipe_help(self):
        with (
            patch("sys.stdin.isatty", return_value=False),
            patch("sys.stdout.isatty", return_value=False),
        ):
            self.assertEqual(cli.main([]), 0)
            self.assertIn("usage: nexus", self.output.getvalue())

    def test_navigate(self):
        with patch.object(wizard, "key", side_effect=["down", "enter"]):
            self.assertEqual(
                wizard.choose("", ["dashboard", "setup"], "host", 0), "setup"
            )

    def test_backup_restore(self):
        exe = self.tmp / "nexus"
        with zipfile.ZipFile(exe, "w") as z:
            for name in ("nexus/router.py", "nexus/cli/__init__.py", "__main__.py"):
                z.writestr(name, "")
        # Match the installed executable even with a group-writable shell umask.
        exe.chmod(0o755)
        original = exe.read_bytes()
        with (
            patch.object(maintenance, "BIN", exe),
            patch.object(maintenance, "BACKUP", self.tmp / "backups" / "cli"),
        ):
            maintenance.manage("backup", False)
            self.assertEqual(maintenance.BACKUP.stat().st_mode & 0o777, 0o600)
            with zipfile.ZipFile(exe, "a") as z:
                z.writestr("example", "")
            with patch("builtins.input", return_value="RESTORE"):
                maintenance.manage("restore", False)
            self.assertEqual(exe.read_bytes(), original)
            self.assertEqual(exe.stat().st_mode & 0o777, 0o755)
            with (
                patch.object(maintenance, "UNIT", exe),
                self.assertRaises(RuntimeError),
            ):
                maintenance.manage("uninstall", False)

    def test_invalid_archive(self):
        script = b"    revision=" + b"a" * 40 + b"\n    sha256=" + b"b" * 64 + b"\n"
        with (
            patch.object(maintenance, "download", side_effect=[script, b"fake"]),
            self.assertRaisesRegex(RuntimeError, "checksum"),
        ):
            maintenance.build_update(self.tmp / "cli")
        self.assertFalse((self.tmp / "cli").exists())
