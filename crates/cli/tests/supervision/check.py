"""Run the example alone or drive an existing CLI against inert executables."""

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI = Path(sys.argv.pop()).resolve() if len(sys.argv) == 2 else None
PROTOCOL = "--paralegal-uncached-v1"


class Protocol(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="supervisor example ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.supervisor = self.bin / "fake supervisor"
        self.driver = self.bin / "paralegal-flow-impl"
        self.rustc = self.bin / "rustc"
        self.shim = self.bin / "paralegal-flow"
        self.cli = self.bin / "cargo-paralegal-flow"
        stub = self.bin / "fixture"
        shutil.copyfile(Path(__file__).with_name("fixture.py"), stub)
        stub.chmod(0o700)
        for path in (self.supervisor, self.driver, self.rustc, self.bin / "cargo"):
            os.link(stub, path)
        self.env = {
            "PATH": os.path.dirname(sys.executable),
            "FIXTURE_LEASE": "held",
            "PARALEGAL_SUPERVISOR": str(self.supervisor),
            "PARALEGAL_SYSROOT": str(self.root),
            "RUSTC": str(self.rustc),
        }
        if CLI:
            shutil.copy2(CLI, self.cli)
            self.shim.symlink_to(self.cli)

    def invoke(self, *args, **changes):
        env = {**self.env, **changes}
        trace = self.bin / "events"
        trace.write_text("")
        result = subprocess.run(
            args,
            cwd=self.root,
            check=False,
            timeout=10,
            capture_output=True,
            env={k: v for k, v in env.items() if v is not None},
        )
        self.events = [json.loads(line) for line in trace.read_text().splitlines()]
        self.roles = [event[0] for event in self.events]
        return result.returncode

    def request(self, *args, **changes):
        return self.invoke(
            self.supervisor,
            *args,
            PARALEGAL_SUPERVISOR_ACTIVE="1",
            PARALEGAL_ARGS="fixture",
            **changes,
        )

    def test_native_driver_arguments_and_environment(self):
        args = [str(self.rustc), "--crate-name", "dep", "a b.rs", "", os.fsdecode(b"\xff")]
        self.assertEqual(self.request(PROTOCOL, self.driver, *args), 0)
        self.assertEqual(self.events[-1], [self.driver.name, args, "fixture"])

    def test_stock_probe(self):
        self.assertEqual(self.request(PROTOCOL, self.rustc, "-vV"), 0)
        self.assertEqual(self.roles, [self.supervisor.name, self.rustc.name])
        self.assertEqual(self.events[-1][1], ["-vV"])

    def test_refusals_never_start_target(self):
        for args, changes, status in [
            (["--unknown", self.rustc, "-vV"], {}, 64),
            ([PROTOCOL, self.cli, "-vV"], {}, 65),
            ([PROTOCOL, self.driver, "-vV"], {}, 66),
            ([PROTOCOL, self.rustc, "-vV"], {"FIXTURE_LEASE": None}, 73),
            ([PROTOCOL, self.rustc, "-vV"], {"FIXTURE_REFUSE": "1"}, 73),
        ]:
            with self.subTest(status=status, changes=changes):
                self.assertEqual(self.request(*args, **changes), status)
                self.assertEqual(self.roles, [self.supervisor.name])

    def test_exit_and_signal(self):
        args = [PROTOCOL, self.driver, self.rustc, "a.rs"]
        self.assertEqual(self.request(*args, FIXTURE_EXIT="42"), 42)
        self.assertEqual(self.request(*args, FIXTURE_TERM="1"), -signal.SIGTERM)

    @unittest.skipUnless(CLI, "requires a prebuilt CLI")
    def test_cargo_subcommand(self):
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                path = str(self.supervisor) if enabled else None
                self.assertEqual(
                    self.invoke(self.cli, "paralegal-flow", PARALEGAL_SUPERVISOR=path), 0
                )
                unit = [self.supervisor.name, self.driver.name] if enabled else [self.driver.name]
                # A successful cache hit without a driver event must fail here.
                self.assertEqual(self.roles, ["cargo", "cargo"] + unit * 2)
                drivers = [e for e in self.events if e[0] == self.driver.name]
                for event, name in zip(drivers, ["member", "excluded_path_dep"]):
                    self.assertEqual(
                        event[1][:5],
                        [
                            str(self.rustc),
                            "--crate-name",
                            name,
                            "source file.rs",
                            "--emit=metadata",
                        ],
                    )
                    self.assertEqual(event[1][-2], "--exec-hash")
                    self.assertTrue(json.loads(event[2]))
        self.assertNotEqual(self.invoke(self.cli, "paralegal-flow", FIXTURE_REFUSE="1"), 0)
        self.assertEqual(self.roles, ["cargo", "cargo", self.supervisor.name])

    @unittest.skipUnless(CLI, "requires a prebuilt CLI")
    def test_launcher(self):
        for args, target in [(["-vV"], self.rustc), (["-", "--print=cfg"], self.driver)]:
            self.assertEqual(self.invoke(self.shim, self.rustc, *args), 0)
            self.assertEqual(self.roles, [self.supervisor.name, target.name])
        self.assertEqual(
            self.invoke(self.shim, self.rustc, "a.rs", FIXTURE_TERM="1"), -signal.SIGTERM
        )
        self.assertEqual(self.invoke(self.shim, self.rustc, "a.rs", FIXTURE_EXIT="42"), 42)
        for first, arg, env in [
            (self.rustc, "@args", {}),
            (self.supervisor, "-vV", {}),
            (self.rustc, "-vV", {"PARALEGAL_SUPERVISOR_ACTIVE": "1"}),
        ]:
            self.assertNotEqual(self.invoke(self.shim, first, arg, **env), 0)
            self.assertEqual(self.roles, [])

    @unittest.skipUnless(CLI, "requires a prebuilt CLI")
    def test_invalid_configuration(self):
        for changes in (
            {"PARALEGAL_SUPERVISOR": value}
            for value in ("", "relative", str(self.shim), str(self.root / "missing"))
        ):
            self.assertNotEqual(self.invoke(self.cli, "paralegal-flow", **changes), 0)
            self.assertEqual(self.roles, [])
        for key in ("RUSTC_WRAPPER", "RUSTC_WORKSPACE_WRAPPER"):
            self.assertNotEqual(self.invoke(self.cli, "paralegal-flow", **{key: "other"}), 0)
            self.assertEqual(self.roles, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
