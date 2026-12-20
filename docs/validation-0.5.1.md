# Feature Atlas 0.5.1

This patch keeps the map format and optional design workflow. It adds evidence fields, narrows several ambiguous matches and rejects inconsistent inputs. See the [English guide](../feature-atlas/README.md) or [الدليل العربي](../feature-atlas/references/usage-ar.md).

## Changes to check when upgrading

- **Code links**. Named imports no longer grant access to unrelated module members. Nested declarations and callback parameters stay local. The linker handles additional Python package imports, Rust parent modules and qualified constructors. The [plugin contract](../feature-atlas/references/plugins.md) includes optional local scope and child module hooks. Full block-level flow and dynamic dispatch remain outside its scope.
- **Evidence**. Inspect the specific edge, its analyzer and the source. `graph.call_confidence` summarizes the entire indexed scope. In design verification, an observed relation supported only by inferred edges still calls for inspection. Imported baselines and test reports are claims supplied by the caller.
- **Impact and tests**. Unindexed starting files generate a warning. Test recommendations expose `reported_cases` and count unique file and name pairs in `reported_test_count`. A failed result takes precedence over skipped and passed results for the same pair. `reported_tests` retains the older list of names.
- **Input integrity**. Git selection caps metadata while reading and checks the index fingerprint against the selected source files. Use a root-level `.json` file for bindings. Use the same scope and analyzer configuration on both sides of a comparison. If the engine identity has changed, take a new baseline before your next change.
- **Writes and reviews**. Maps reject repeated JSON keys, invalid revision types and multiple hard links. The writer checks its lock, source and staged bytes before publication. Design saves need private permissions and hard-link support. A fresh session identifier is required for each retry. Isolated review is still the host's responsibility.
- **Installation**. The installer and diagnostics check the skill header. Windows forwarding handles relative design paths. Only the shipped booking example files enter the WSL bundle. Release archives read committed Git blobs directly to avoid checkout line-ending conversions.

## Reproducing validation

Use an isolated home and a clean extraction. Follow the [setup guide](../feature-atlas/README.md#set-up-a-trusted-tool-checkout) with the matching engine, skill and locked dependencies. Run first without Dart, then enable the optional worker for Dart-specific tests.

```sh
feature-atlas/bin/feature-atlas --version
feature-atlas/bin/feature-atlas doctor
python3 -IB scripts/test_map.py
python3 -IB -m unittest discover -s feature-atlas/tests
python3 -IB -m unittest discover -s feature-atlas/windows
feature-atlas/venv/bin/python -IB -m unittest discover -s feature-atlas/lib -v
feature-atlas/bin/feature-atlas impact --root examples/booking --file src/notices.py --scope src --analyzer auto
```

The booking result should match the [four reference fields](booking-impact.json). With no extra bindings, notice delivery is direct, booking confirmation is a caller, and the planned reminder has a product link only.

The [validation workflow](../.github/workflows/validation.yml) covers macOS and Linux on ARM64 and x86_64 plus Windows with WSL 2. A configured job alone does not establish a pass. The host tests exercise local payloads, retry behavior and recorded replies for Codex, Claude, Gemini, Hermes, OpenCode, Antigravity and the generic adapter. Actual model sessions require separate checks. [Earlier 0.5.0 runs](validation-0.5.0.md) apply only to that release.

Build from the reviewed commit with `python3 -IB scripts/package_release.py v0.5.1 dist` into a new directory. Compare the three archives with `SHA256SUMS`. The [release workflow](../.github/workflows/release.yml) handles provenance separately on the matching tag. A local checksum alone cannot establish release origin.
