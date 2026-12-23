import contextlib
import io
import json
import os
from importlib import import_module
from unittest.mock import patch

from support import Isolated

from nexus import cli
from nexus.cli.registry import COMMANDS, GROUPS
from nexus.services import settings, status

# The package also exports a function called main. Resolve the module explicitly.
cli_main = import_module("nexus.cli.main")


class CliTests(Isolated):
    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with (
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
            patch.dict(os.environ, SSH_CONNECTION=""),
            # Simulate elevation for dispatch only. Temporary files belong to the test user.
            patch.object(cli_main, "os", wraps=os) as cli_os,
        ):
            cli_os.geteuid.return_value = 0
            result = cli.main(list(args))
        return result, out.getvalue(), err.getvalue()

    def test_ssh_route_exception_requires_fresh_connected_ap(self):
        self.mock("nexus.network.access.ingress", return_value="labap")
        self.mock("time.time", return_value=1000)
        action = self.mock("nexus.cli.commands.wan.auto.auto")
        for timestamp, connected, code in (
            (1, True, 1),
            (1001, True, 1),
            (990, False, 1),
            (990, True, 0),
        ):
            status.HEALTH.write_text(
                json.dumps(
                    {
                        "timestamp": timestamp,
                        "ap": {"interface": "labap", "connected": connected},
                    }
                )
            )
            with self.subTest(timestamp=timestamp, connected=connected):
                self.assertEqual(self.invoke("router", "wan", "auto")[0], code)
        action.assert_called_once()

    def test_all_commands_register(self):
        parser = cli.parser()
        args = [(name,) for name in COMMANDS] + [
            (group, name) for group, (_, names) in GROUPS.items() for name in names
        ]
        self.assertEqual(len(args), 49)
        for a in args:
            with self.subTest(command=a):
                out = io.StringIO()
                with (
                    self.assertRaises(SystemExit) as exitcode,
                    contextlib.redirect_stdout(out),
                ):
                    parser.parse_args([*a, "--help"])
                self.assertEqual(exitcode.exception.code, 0)
                self.assertIn("usage: nexus " + " ".join(a), out.getvalue())

    def test_only_current_groups_are_accepted(self):
        parser = cli.parser()
        self.assertEqual(set(GROUPS), {"wan", "lan", "ap", "config", "vpn"})
        for old in ("uplink", "wifi", "access-point"):
            with (
                self.subTest(name=old),
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as error,
            ):
                parser.parse_args([old, "status"])
            self.assertEqual(error.exception.code, 2)

    def test_command_group_dispatch(self):
        switch = self.mock(
            "nexus.cli.commands.wan.switch.switch", return_value="Selected."
        )
        self.assertEqual(
            self.invoke("wan", "switch", "mobile", "--strict", "--dry-run")[0], 0
        )
        switch.assert_called_once_with("mobile", True, True)
        update = self.mock(
            "nexus.cli.commands.ap.password.reset.update", return_value="Preview."
        )
        self.assertEqual(self.invoke("ap", "password", "reset", "--dry-run")[0], 0)
        update.assert_called_once_with(rotate=True, dry_run=True)

    def test_lan_json(self):
        for name, expected in (
            ("status", {"profile_active": True}),
            ("clients", [{"ipv4": "10.42.0.12"}]),
            ("dhcp", {"leases_available": False, "leases": []}),
        ):
            with self.subTest(command=name):
                prefix = f"nexus.cli.commands.lan.{name}"
                self.mock(prefix + ".read", return_value=self.st)
                report = self.mock(prefix + "." + name, return_value=expected)
                code, out, err = self.invoke("lan", name, "--json")
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(json.loads(out), expected)
                report.assert_called_once_with(self.c)

    def test_lan_gateway_uses_protected_update(self):
        action = cli.parser().parse_args(["lan", "gateway", "10.20.0.1/24"])
        self.assertTrue(action.privileged)
        self.assertEqual(action.risk, "all")
        self.mock("nexus.services.settings.check_subnet")
        update = self.mock(
            "nexus.cli.commands.lan.gateway.update", wraps=settings.update
        )
        code, out, err = self.invoke("lan", "gateway", "10.20.0.1/24", "--dry-run")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("10.20.0.1/24", out)
        update.assert_called_once_with("ap.gateway", "10.20.0.1/24", dry_run=True)

    def test_lan_gateway_apply_and_ssh_guard(self):
        self.key(self.c.ap)
        self.mock("nexus.services.settings.check_subnet")
        self.mock("nexus.services.settings.running", return_value=False)
        self.mock("nexus.services.settings.active", return_value="")
        self.mock("nexus.network.profiles.run", return_value=self.c.ap.uuid)
        update = self.mock(
            "nexus.cli.commands.lan.gateway.update", wraps=settings.update
        )
        with patch(
            "nexus.network.access.ingress", side_effect=RuntimeError("Unsafe over SSH")
        ):
            code, out, err = self.invoke("lan", "gateway", "10.20.0.1/24")
            self.assertEqual((code, out), (1, ""))
            self.assertIn("SSH", err)
            update.assert_not_called()
        code, out, err = self.invoke("lan", "gateway", "10.20.0.1/24")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Renew client DHCP leases", out)
        update.assert_called_once_with("ap.gateway", "10.20.0.1/24", dry_run=False)

    def test_same_gateway_needs_no_lease_renewal(self):
        for tail in ([], ["--dry-run"]):
            code, out, err = self.invoke(
                "router", "lan", "gateway", self.c.ap.gateway, *tail
            )
            self.assertEqual((code, err), (0, ""))
            self.assertIn("unchanged", out)
            self.assertNotIn("Renew", out)

    def test_interactive_add(self):
        add = self.mock("nexus.cli.commands.wan.add.add", return_value="Saved.")
        self.mock(
            "builtins.input", side_effect=["lab", "", "sample", "", "300", "", "yes"]
        )
        self.assertEqual(self.invoke("wan", "add")[0], 0)
        add.assert_called_once_with(
            "lab", "wifi", "auto", "sample", 300, True, True, False
        )

    def test_argument_errors(self):
        with contextlib.redirect_stderr(io.StringIO()):
            for args in (
                ["wan", "switch"],
                ["wan", "priority", "test", "bad"],
                ["ap", "password", "reset", "--password", "x"],
                ["config", "get"],
                ["lan", "gateway"],
            ):
                with self.assertRaises(SystemExit) as error:
                    cli.parser().parse_args(args)
                self.assertEqual(error.exception.code, 2)

    def test_empty_config_key_is_not_a_request_for_all_settings(self):
        for args in (
            ["get", ""],
            ["set", "", "true"],
            ["set", "", "true", "--dry-run"],
        ):
            with self.subTest(args=args):
                code, out, err = self.invoke("router", "config", *args)
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertIn("key", err)
        self.assertIn("uplinks", json.loads(self.invoke("router", "config", "show")[1]))

    def test_empty_selector_never_falls_back_to_all_links(self):
        for tail in ([], ["--dry-run"]):
            code, out, err = self.invoke("router", "wan", "test", "", *tail)
            self.assertEqual((code, out), (1, ""))
            self.assertIn("Unknown uplink", err)
        self.assertEqual(
            self.invoke("vpn", "setup", "--hostname", "", "--dry-run")[0], 1
        )

    def test_json(self):
        for command, target, data in [
            ("wan list", "wan.list.uplinks", {"link": {"connected": False}}),
            ("wan status", "wan.status.uplink_status", {"active": "home"}),
            ("status", "status.status", {"ap": {"enabled": True}}),
            ("ap clients", "ap.clients.clients", [{"signal_dbm": -40}]),
        ]:
            self.mock("nexus.cli.commands." + target, return_value=data)
            self.mock("nexus.cli.commands.ap.clients.read", return_value=self.st)
            code, out, err = self.invoke(*command.split(), "--json")
            self.assertEqual(code, 0, err)
            self.assertEqual(json.loads(out), data)
            self.assertNotIn("\x1b", out)

    def test_vpn_json_survives_nested_parser_defaults(self):
        self.mock("nexus.vpn.service.info", return_value={"installed": False})
        for args in (["--json"], ["--json", "status"], ["status", "--json"]):
            code, out, err = self.invoke("vpn", *args)
            self.assertEqual((code, err), (0, ""))
            self.assertEqual(json.loads(out), {"installed": False})

    def test_inherited_json_must_not_dispatch_text_only_vpn_actions(self):
        vpn = self.mock("nexus.cli.commands.vpn.execute")
        for argv in (
            ["--json", "down", "--yes"],
            ["--json", "ping", "lab"],
            ["routes", "--json", "enable"],
            ["--json", "routes", "disable", "--dry-run"],
        ):
            with self.subTest(args=argv):
                code, out, err = self.invoke("vpn", *argv)
                self.assertNotEqual(code, 0)
                self.assertIn("--json", err)
                self.assertEqual(out, "")
        vpn.assert_not_called()

    def test_missing_dependencies(self):
        self.mock("shutil.which", return_value=None)
        code, out, err = self.invoke("status", "--json")
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("doctor", err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(self.invoke("doctor")[0], 1)

    def test_failure_exit(self):
        self.mock(
            "nexus.cli.commands.wan.switch.switch",
            side_effect=RuntimeError("Gateway unavailable"),
        )
        code, out, err = self.invoke("wan", "switch", "mobile")
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("Gateway unavailable", err)

    def test_service_dry_runs(self):
        for command in ("start", "stop", "restart"):
            code, out, err = self.invoke(command, "--dry-run")
            self.assertEqual(code, 0, err)
            self.assertIn(command, out)

    def test_version(self):
        code, out, err = self.invoke("version")
        self.assertEqual(code, 0, err)
        self.assertRegex(out, r"\d+\.\d+\.\d+")
