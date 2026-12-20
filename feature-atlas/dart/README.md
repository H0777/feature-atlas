# Dart analyzer worker

The optional worker resolves selected Dart library files, including Dart files
from a Flutter app. It understands calls, constructors, imports, inheritance,
interfaces and mixins from analyzer elements. It uses a memory filesystem
containing the selected files and SDK library sources embedded at build time.
It reads no project package metadata. It never runs the analyzed application,
builder scripts or plugins. Before any input is read the worker activates
the macOS sandbox, verifies its Windows AppContainer token or enables a Linux seccomp filter synchronized across all Dart
runtime threads. Linux allows in-process threads while denying file opens,
socket creation and child processes. A failed sandbox stops analysis.

## Build locally on Windows x64

After native setup, run in PowerShell from this directory with a trusted Dart
3.12.2 SDK. Set $sdk to the SDK directory. Skip the first pub command when
all locked dependencies are already cached. The generated bin/atlas_dart.exe
is local to this installation. Each invocation runs a temporary copy inside
a separate Windows AppContainer, without requiring WSL or Docker.

Confirm that doctor reports dart_analyzer_available after building. Windows 11
x64 passed the native analyzer tests. On hosted Windows Server 2022 and 2025
the Dart VM could not load its embedded snapshot inside AppContainer. The
startup probe excludes an unavailable helper from automatic selection. Use
structural analysis on those hosts. Explicit Dart requests require a working
worker and never retry without isolation.

~~~powershell
$sdk = 'C:\Tools\dart-sdk'
& "$sdk\bin\dart.exe" --disable-analytics pub get --enforce-lockfile
py -3 -IB build.py $sdk
..\venv\Scripts\python.exe -IB -X utf8 -m unittest discover -s ..\lib -p test_dart_backend.py
~~~

## Build locally on macOS or Linux

Build on the same OS and CPU architecture as the target machine (arm64 or
x86_64). For Windows with WSL2, use the Linux SDK and build inside the Linux
distribution. Linux requires glibc and libseccomp.so.2, with Landlock ABI 3
or later enabled for the Graphify worker. Run `feature-atlas doctor` first.

Use a trusted Dart SDK. The tested SDK is 3.12.2 with analyzer 10.1.0. Set
`SDK` to the SDK directory containing `bin/dart`. A Flutter installation can
supply it from `bin/cache/dart-sdk`. Run from this directory.

```sh
python3 -IB build.py "$SDK"
../venv/bin/python -IB -m unittest discover -s ../lib -p test_dart_backend.py
```

The build is offline and verifies `pubspec.lock` against the local Pub cache.
If the pinned packages have not been downloaded, populate the cache explicitly
on a connected build machine with `"$SDK/bin/dart" --disable-analytics pub get --enforce-lockfile`
from this tool directory. Then repeat the build. Keep the resulting local
`bin/atlas_dart` executable beside this source. The binary and generated files
under `.dart_tool` stay outside source control. Moving the installed worker
does not require a Flutter checkout or network connection.

## Analyze a checkout

From a project root, choose the approved Dart files or folders. If local
imports use `package:booking_app/`, supply that project's explicit package
name. This maps the prefix to the selected files in `lib/` only.

```sh
feature-atlas index --root "$PWD" --scope lib --dart-analyzer --dart-package booking_app
feature-atlas impact --root "$PWD" --scope lib --file lib/app.dart --dart-analyzer --dart-package booking_app
```

Omit `--dart-package` if the project only uses relative imports. Keep both
engine and package options consistent across indexing, tracing, impact
queries and imported test reports. The worker binary fingerprint and package
name participate in cache identity. A cache miss re-resolves the selected
Dart units together so cross-file changes can alter the meaning of a call.

Flutter framework dependencies and third-party packages are outside the
snapshot. Dynamic invocations, inherited framework behavior, generated code
and unselected files can leave gaps. Missing packages and syntax errors can
produce partial results. The worker emits fixed warnings, never raw diagnostics.
When no worker is installed, explicitly requesting it fails. The standard
Graphify engine remains available without these options.
