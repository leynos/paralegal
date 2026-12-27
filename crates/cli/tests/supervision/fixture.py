#!/usr/bin/env python3
"""Inert Unix protocol example. Every executable is a copy of this fixture."""

import json
import os
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).absolute().parent
RUSTC = str(ROOT / "rustc")
DRIVER = str(ROOT / "paralegal-flow-impl")
ROLE = Path(sys.argv[0]).name
ARGS = sys.argv[1:]


def record():
    with (ROOT / "events").open("a") as log:
        print(json.dumps([ROLE, ARGS, os.environ.get("PARALEGAL_ARGS")]), file=log)


def supervise():
    # Fake custody checks only. Environment variables cannot prove admission.
    if ARGS[:1] != ["--paralegal-uncached-v1"] or len(ARGS) < 3:
        sys.exit(64)
    program, *args = ARGS[1:]
    if program not in (DRIVER, RUSTC) or not os.path.samefile(program, __file__):
        sys.exit(65)
    if program == DRIVER and args[0] != RUSTC:
        sys.exit(66)
    if os.getenv("FIXTURE_LEASE") != "held" or os.getenv("FIXTURE_REFUSE"):
        sys.exit(73)
    if os.getenv("PARALEGAL_SUPERVISOR_ACTIVE") != "1":
        sys.exit(74)
    os.execv(program, [program, *args])


def cargo():
    if ARGS[0] == "metadata":
        print(
            json.dumps(
                {
                    "packages": [],
                    "workspace_members": [],
                    "workspace_default_members": [],
                    "version": 1,
                    "resolve": None,
                    "workspace_root": str(ROOT),
                    "target_directory": str(ROOT / "target"),
                    "metadata": None,
                }
            )
        )
        return
    assert ARGS[0] == "check"
    assert ARGS[ARGS.index("--target-dir") + 1] == str(ROOT / "target/paralegal")
    flags = os.environ["CARGO_ENCODED_RUSTFLAGS"].split("\x1f")
    assert flags[-2] == "--exec-hash"
    wrapper = os.environ["RUSTC_WRAPPER"]
    assert wrapper == str(ROOT / "paralegal-flow")
    assert os.environ["RUSTC"] == RUSTC
    # Model the two Cargo unit shapes without asking Cargo to compile anything.
    for name in ("member", "excluded_path_dep"):
        env = os.environ.copy()
        if name == "member":
            env["CARGO_PRIMARY_PACKAGE"] = "1"
        result = subprocess.run(
            [wrapper, RUSTC, "--crate-name", name, "source file.rs", "--emit=metadata", *flags],
            env=env,
            check=False,
            timeout=5,
        )
        if result.returncode:
            sys.exit(1)


if __name__ == "__main__":
    record()
    if ROLE == "fake supervisor":
        supervise()
    elif ROLE == "cargo":
        cargo()
    elif ROLE in ("rustc", "paralegal-flow-impl"):
        if os.getenv("FIXTURE_TERM"):
            os.kill(os.getpid(), signal.SIGTERM)
        sys.exit(int(os.getenv("FIXTURE_EXIT", "0")))
    else:
        sys.exit(64)
