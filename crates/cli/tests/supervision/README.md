# Per-unit supervisor experiment

[Gauss #357](https://github.com/leynos/gauss/issues/357) stopped before
graph extraction because Paralegal replaces Cargo's general wrapper and
runs the compiler inside the analyser. Supervising a later stock compiler
cannot cover that embedded work.

On Unix, an approved runner can set `PARALEGAL_SUPERVISOR` to one absolute
executable path before invoking `cargo paralegal-flow`. Leave it unset for
the existing behaviour. Empty, relative, missing and non-executable paths
are errors. A non-empty inherited `RUSTC_WRAPPER` must name the same path.
A workspace wrapper is unsupported. Check Cargo configuration as well as
the environment before opting in. Never discard an existing admission
policy to make the experiment run.

## Executable contract

The CLI pins the child compiler to its toolchain's `bin/rustc`. Cargo
still invokes the general Paralegal launcher for members and dependencies,
including excluded path dependencies. The launcher checks the compiler
position and rejects response files. It replaces itself with one of these
native argument vectors, with each bracketed item a separate argument.

```text
[supervisor] [--paralegal-uncached-v1] [paralegal-flow-impl] [rustc] [args…]
[supervisor] [--paralegal-uncached-v1] [rustc] [query args…]
```

The existing trivial-query allow-list selects the second form. Mixed target
probes and metadata compilations follow the driver path. Both forms require
supervision. Preserve the executable, arguments, working directory, standard
streams, jobserver and analysis environment. The driver consumes its own
compiler argument and private execution hash. Do not reparse the command
as shell text or send the driver arguments to stock rustc.

The trusted supervisor must perform the following steps.

- Reject unsupported protocols, missing custody and recursive admission.
  Verify actual scope membership before starting the selected executable.
  `PARALEGAL_SUPERVISOR_ACTIVE=1` guards against re-entry only.
- Admit one unit at a time per request. Never hold a compiler slot around
  Cargo, pass through another admission wrapper or use a shared compilation
  cache for the request. Fail closed if uncached admission is unavailable.
- Use exec or forward cancellation and reap children. Preserve exit status
  and signal termination. Cancel the whole job on orchestration failure and
  account for remaining work before releasing capacity. Cargo may translate
  a unit failure to its own non-zero status.

The runner must hold verified cleanup leases for the effective target and
build directories before queueing through final writes. Use an isolated
toolchain, fresh target and build directories and a private working directory.
Cargo can reuse fresh units without invoking any wrapper. The execution hash
includes the supervisor path and modification time, but cannot prove graph
freshness. Check Cargo success, expected dependency dumps, current graphs,
entry points and markers independently. Reject empty or stale results.

This interface trusts the configured executable. It provides no admission
or lease implementation and assumes no existing supervisor supports it.

## Compiler-free checks

From the repository root, run the inert example with Python 3 on Unix.

```sh
python3 -IB crates/cli/tests/supervision/check.py
```

The fixture accepts only its own hard-linked stand-ins. It exercises native
arguments, refusal, status and signal handling. Its simulated lease and
recorded calls provide no evidence of real admission or graph extraction.

To also exercise the Rust entry points, supply an already built, patched
CLI. The test copies it to a temporary prefix with fake Cargo, compiler,
supervisor and driver executables. No toolchain or project build is started.

```sh
python3 -IB crates/cli/tests/supervision/check.py /absolute/path/to/cargo-paralegal-flow
```

The Cargo stand-in models member and excluded dependency calls. Qualifying
real Cargo scheduling, compiler containment, cancellation and graph coverage
requires a separate managed trial with positive and deliberately violating
fixtures, including a removed-marker control.
