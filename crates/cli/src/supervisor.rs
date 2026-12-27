//! Opt-in, per-invocation supervision of the executable that actually compiles.

use std::ffi::{OsStr, OsString};
use std::path::{Path, PathBuf};
use std::process::Command;

use anyhow::ensure;

const SUPERVISOR: &str = "PARALEGAL_SUPERVISOR";
const ACTIVE: &str = "PARALEGAL_SUPERVISOR_ACTIVE";
const PROTOCOL: &str = "--paralegal-uncached-v1";

/// Validate the opt-in before Cargo starts and again in each launcher.
pub(super) fn configured() -> anyhow::Result<Option<PathBuf>> {
    ensure!(
        std::env::var_os(ACTIVE).is_none(),
        "recursive Paralegal supervisor invocation"
    );
    let Some(path) = std::env::var_os(SUPERVISOR).map(PathBuf::from) else {
        return Ok(None);
    };
    ensure!(cfg!(unix), "Paralegal supervision requires Unix exec");
    ensure!(
        path.is_absolute() && path.is_file(),
        "{SUPERVISOR} must name one absolute executable file"
    );
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        ensure!(
            path.metadata()?.permissions().mode() & 0o111 != 0,
            "{SUPERVISOR} has no execute permission"
        );
    }
    ensure!(
        !super::shim_points_at(&path, &std::env::current_exe()?),
        "{SUPERVISOR} cannot be the Paralegal CLI or launcher"
    );
    ensure!(
        std::env::var_os("RUSTC_WORKSPACE_WRAPPER").is_none_or(|v| v.is_empty()),
        "supervision does not support RUSTC_WORKSPACE_WRAPPER"
    );
    Ok(Some(path))
}

/// Bind supervisor mode to the same toolchain used for Cargo and the driver.
pub(super) fn configure_cargo(cmd: &mut Command, supervisor: &Path) -> anyhow::Result<()> {
    // An inherited wrapper may enforce mandatory admission. Never silently
    // replace a different policy with the supervisor selected for this run.
    if let Some(wrapper) = std::env::var_os("RUSTC_WRAPPER").filter(|v| !v.is_empty()) {
        ensure!(
            Path::new(&wrapper) == supervisor,
            "RUSTC_WRAPPER conflicts with {SUPERVISOR}"
        );
    }
    let rustc = super::toolchain_root().join("bin/rustc");
    ensure!(
        rustc.is_absolute() && rustc.is_file(),
        "supervision requires an absolute toolchain with bin/rustc"
    );
    cmd.env("RUSTC", rustc);
    Ok(())
}

/// Refuse ambiguous compiler positions and arguments hidden in response files.
pub(super) fn validate_unit(
    supervisor: &Path,
    rustc: &OsStr,
    args: &[OsString],
) -> anyhow::Result<()> {
    // A configured Cargo workspace wrapper can also occupy argv[1].
    // Require the precise executable selected by the orchestrator.
    let compiler = super::toolchain_root().join("bin/rustc");
    ensure!(
        compiler.is_absolute() && compiler.as_os_str() == rustc,
        "expected the pinned rustc directly after the Paralegal launcher"
    );
    ensure!(
        !args
            .iter()
            .any(|arg| arg.as_encoded_bytes().starts_with(b"@")),
        "supervised response files are unsupported"
    );
    let driver = std::env::current_exe()?.with_file_name(super::ANALYZER_IMPL_NAME);
    ensure!(
        !super::shim_points_at(supervisor, &driver)
            && !super::shim_points_at(supervisor, &compiler),
        "{SUPERVISOR} cannot be the compiler or analyser"
    );

    Ok(())
}

/// Keep the launcher’s executable selection and native arguments intact.
/// The marker rejects re-entry. Only the supervisor can establish custody.
pub(super) fn command(supervisor: &Path, program: &OsStr) -> Command {
    let mut cmd = Command::new(supervisor);
    cmd.env(ACTIVE, "1").arg(PROTOCOL).arg(program);
    cmd
}
