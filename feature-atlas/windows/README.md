# Native Windows x64

[Verify the Windows archive](../README.md#verify-the-release) and extract into a new, private local NTFS directory outside the project. Use an ordinary Windows account with a standard python.org x64 installation including venv and ensurepip.

**Windows x64** runs directly from PowerShell without WSL. Use the Windows ZIP and standard 64-bit CPython 3.12.6 or later in the 3.12 series, 3.13 or 3.14. From the extracted release root run

```powershell
py -3 -IB .\feature-atlas\run.py install
py -3 -IB .\feature-atlas\run.py doctor
py -3 -IB .\feature-atlas\run.py trace --root .\examples\booking --scope src --analyzer auto --feature confirm-booking
```

Add `--register` to the Windows install command to copy the skill to `%USERPROFILE%\.agents\skills\feature-atlas`. For WSL see the [optional bridge](#optional-wsl-2-bridge).

Use `install --check` first for a preflight. For offline setup use `install --wheelhouse DIR` with all wheels from the matching requirements-windows lock. The parser runs in a Windows AppContainer with no additional capabilities and child processes blocked. The installer and doctor test it. Do not bypass a failed check. Keep the tool directory private and in place. To upgrade, start with a fresh extraction and retire any older registered copy after checking its contents.

Give the agent the absolute path to run.py and an explicit project root. Use local paths, avoiding junctions, alternate data streams, UNC shares and redirected directories. Keep paths short on systems with the traditional Windows path limit. Use `py -3 -IB .\feature-atlas\run.py cleanup` to remove eligible cached snapshots. If your agent only searches CODEX_HOME/skills, place one verified skill copy there instead of registering twice. The registration option never overwrites a different skill or edits PATH. To unregister, remove only the registered copy after checking its contents.

## Optional analyzers

The optional [Dart worker](../dart/README.md) runs on Windows 11 x64.
Check dart_analyzer_available in doctor after building. Hosted Windows Server
runners block the Dart VM from loading its snapshot inside AppContainer.
The default structural analyzer remains usable there. The separate
container-based semantic providers need an existing local Linux container engine
and a trusted, preloaded immutable image. Windows uses the Docker Desktop Linux
engine named pipe. Standard structural analysis does not require Docker or WSL.

## Optional WSL 2 bridge

This optional bridge runs the Linux CLI from a Windows terminal. Register the [three skill files](../../skills/feature-atlas/) separately in your Windows agent and set the trusted bridge path. Use a complete, **trusted** release or checkout, separate from the project you inspect. Both the bridge and the Linux installer execute code from that checkout.

Follow [release verification](../README.md#verify-the-release) on Windows before extracting the ZIP or invoking the bridge.

## Prerequisites

- Windows 10 or 11 with [current WSL 2](https://learn.microsoft.com/windows/wsl/basic-commands) and Windows Python 3.9+. Use `python` in place of `py -3` if needed.
- A WSL 2 distribution with a regular, non-root user and a native Linux home. The guest bootstrap uses `/usr/bin/python3` (3.9+), `stat` and `wslpath`.
- The [Linux installer](../install.py) requires 64-bit CPython 3.14 with the GIL, venv and ensurepip, installed in `/usr/bin` or `/usr/local/bin`. It needs glibc, libseccomp.so.2 and enabled Landlock ABI 3 or newer. Some WSL kernels lack Landlock. Run the preflight below before installing. If isolation is unavailable, use a Linux environment that passes the check.

## PowerShell

Run from the release root on a Windows drive or a WSL share. Choose a name reported by `wsl.exe --list --verbose`. Omit `--distro Ubuntu` to select the default distribution.

```powershell
$atlas = '.\feature-atlas\windows\atlas_wsl.py'
py -3 -IB $atlas --distro Ubuntu install --check
py -3 -IB $atlas --distro Ubuntu install
py -3 -IB $atlas --distro Ubuntu doctor
py -3 -IB $atlas --distro Ubuntu trace --root '.\examples\booking' --scope src --feature confirm-booking
py -3 -IB $atlas --distro Ubuntu index --root 'C:\Projects\My App' --scope src
```

The check temporarily stages the release and removes it on exit. Installation uses hash-pinned Linux wheels from PyPI. For offline installation supply `install --wheelhouse 'C:\wheels'` with the Linux wheels for the distribution's architecture. The installer runs `doctor` and checks a synthetic trace before switching `~/.feature-atlas-wsl/current` to the new release. Reinstall from an updated trusted checkout to upgrade. Previous successful releases stay in the private Linux directory. A failed setup leaves the previous launcher active.

The bridge transfers selected text sources, normalizes line endings and restores the map engine link even when Git checked it out as plain text. It excludes existing virtual environments and the optional compiled Dart helper. The Linux cache remains in `~/.cache/feature-atlas`.

Use a drive path, a path relative to the Windows terminal, a same-distribution share such as `\\wsl.localhost\Ubuntu\home\me\app`, or an absolute Linux path such as `/home/me/app` for `--root`. Use complete option names and avoid drive-relative forms such as `C:demo` or parent traversal (`..`). Keep scopes and file options relative to that root. Windows backslashes in these options are converted to forward slashes. Prefer a Linux project directory if a mounted drive cannot provide the required file operations or permissions.

The launcher preserves the command's exit code and passes stdin, stdout and stderr through directly. For JSON writes use a harness that sends UTF-8 bytes on stdin. The standard approval and revision checks still apply.

## Optional PowerShell shortcut

For [PowerShell 7.3 or newer](https://learn.microsoft.com/powershell/module/microsoft.powershell.core/about/about_preference_variables#psnativecommandargumentpassing), copy this function into your current-user PowerShell profile or paste it into a session. First replace the two absolute paths with the physical locations of a trusted Python executable and this release on your machine. Keep both outside the projects you inspect. The example selects Ubuntu explicitly.

```powershell
function Invoke-FeatureAtlasWsl {
    $python = 'C:\Program Files\Python314\python.exe'
    $bridge = 'C:\Tools\FeatureAtlas\feature-atlas\windows\atlas_wsl.py'
    $PSNativeCommandArgumentPassing = 'Standard'
    $OutputEncoding = [System.Text.UTF8Encoding]::new($false)
    if ($MyInvocation.ExpectingInput) {
        $input | & $python -IB $bridge --distro Ubuntu @args
    } else {
        & $python -IB $bridge --distro Ubuntu @args
    }
}

Invoke-FeatureAtlasWsl doctor
Invoke-FeatureAtlasWsl trace --root 'C:\My Projects\Booking' --scope src --feature confirm-booking
```

Arguments are forwarded individually. The function accepts a UTF-8 JSON text pipeline and leaves the native exit status in `$LASTEXITCODE`. Use the Python entrypoint directly for byte streams. For an explicitly approved write, first review the existing map and the proposed JSON record. Only the designated writer should run the final command using the fresh token from that same checkout.

```powershell
$projectRoot = 'C:\My Projects\Booking'
$current = Invoke-FeatureAtlasWsl read --root $projectRoot | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or -not $current.token) { throw 'Read failed or missing token' }
$current
# Only after review and explicit approval
Get-Content -Raw -Encoding utf8 -LiteralPath 'C:\Reviewed\record.json' -ErrorAction Stop |
    Invoke-FeatureAtlasWsl apply --root $projectRoot --writer-approved --expect $current.token
```

## Verification

Run `py -3 -IB -m unittest discover -s feature-atlas/windows -p test_atlas_wsl.py` for synthetic tests. The filesystem activation test needs POSIX semantics. These tests use simulated WSL responses. Verify on the target machine with the preflight, doctor and example trace above.
