# Feature Atlas

[الدليل بالعربي](references/usage-ar.md) · [Booking example](../examples/booking/)

`trace` starts with a feature in the Markdown map and finds symbols and relationships in the file named by its product record. `impact` goes the other way: given a file, it separates features that name the file from features one code relation away and from dependencies recorded only in the product map. Graphify reads the selected source; it does not run it. The [Markdown map](../README.md#try-the-map-first) also works on its own with the Python standard library.

[Optional 0.8.0 workflows and limits](../docs/validation-0.8.0.md) include draft auditing, evidence IDs, independent review handoffs and multi-arm scoring. The [0.7.0 guide](../docs/validation-0.7.0.md) describes the explicit claim guard. The [0.6.0 guide](../docs/validation-0.6.0.md) covers Git comparisons, coverage, language servers and the explorer.

## Verify the release

Choose the archive for your platform for version 0.9.0 from [GitHub Releases](https://github.com/H0777/feature-atlas/releases). Local development archives have no GitHub attestation. Verify the **unopened archive** with a trusted [GitHub CLI](https://cli.github.com/manual/gh_attestation_verify) before extracting it or running any bundled code. Use one command for your platform.

**macOS and Linux**

```sh
gh attestation verify feature-atlas-0.9.0.tar.gz --repo H0777/feature-atlas --source-ref refs/tags/v0.9.0 --signer-workflow H0777/feature-atlas/.github/workflows/release.yml
```

**Windows PowerShell**

```powershell
gh attestation verify feature-atlas-0.9.0-windows.zip --repo H0777/feature-atlas --source-ref refs/tags/v0.9.0 --signer-workflow H0777/feature-atlas/.github/workflows/release.yml
if ($LASTEXITCODE -ne 0) { throw 'Release verification failed' }
```

Stop on any error. The attestation binds the archive digest to this repository, tag and build workflow. For a particular trusted commit, also pass `--source-digest` with its full Git SHA. To check the standalone instructions or checksum manifest, substitute `feature-atlas-skill-0.9.0.zip` or `SHA256SUMS` for the archive name. A checksum from the same unverified source alone cannot establish origin.

Extract into a new user-owned directory. Keep the launcher outside the inspected project. The `doctor` command checks the runtime after setup. It cannot detect every change to an installed copy. If in doubt, start from a freshly verified archive. For offline transfer, verify on a connected trusted machine and compare SHA-256 hashes after copying.

## Set up a trusted tool checkout

Use the **root of this trusted release**, outside projects you intend to analyze. Keep the files together. The native package uses the relative link from `feature-atlas/lib/living_map.py` to `scripts/map.py`. Extract a tar archive with links and executable permissions preserved on Unix. The Windows ZIP carries a plain-text link target and loads the original scripts/map.py.

| Host | Analyzer | Requirements |
| --- | --- | --- |
| macOS, Apple Silicon or Intel | Local process | macOS sandbox, 64-bit CPython 3.14 with GIL, venv and ensurepip |
| Linux, arm64 or x86_64 | Local process | Same Python build, glibc 2.17+, [Landlock ABI 3+](https://docs.kernel.org/userspace-api/landlock.html) enabled, libseccomp.so.2 |
| Windows x64 | [Native PowerShell](windows/README.md) | Standard x64 CPython 3.12.6+ within 3.12, 3.13 or 3.14, local NTFS, AppContainer |
| Windows (optional) | [WSL 2 bridge](windows/README.md) | Windows Python 3.9+, [WSL 2](https://learn.microsoft.com/windows/wsl/install) with a Linux distribution meeting the Linux requirements |

The standalone Markdown CLI `scripts/map.py` runs separately with Python 3.9+. The code analyzer needs its own interpreter and sandbox. On Debian and Ubuntu, the library package is `libseccomp2`. Install the venv support for your Python build. Use a regular user account. A failed isolation check stops setup. Git is needed for `impact --diff`. Build the [optional Dart worker](dart/README.md) on the host where the engine runs.

On macOS or Linux, run the following from the release root.

```sh
python3.14 -IB feature-atlas/run.py install --check
python3.14 -IB feature-atlas/run.py install
python3.14 -IB feature-atlas/run.py doctor
ATLAS="$(pwd -P)/feature-atlas/bin/feature-atlas"
DEMO="$(pwd -P)/examples/booking"
```

On Windows x64 use PowerShell directly. To run in WSL 2 explicitly, insert `--distro Ubuntu` before each command, substituting your distribution name.

```powershell
py -3 -IB .\feature-atlas\run.py install --check
py -3 -IB .\feature-atlas\run.py install
py -3 -IB .\feature-atlas\run.py doctor
py -3 -IB .\feature-atlas\run.py trace --root '.\examples\booking' --scope src --analyzer auto --feature confirm-booking
```

The installer (`feature-atlas/install.py`) selects the architecture, checks confinement and creates or validates a private venv. It runs a synthetic booking trace before reporting success. Add `--wheelhouse DIR` after `install` to use local wheels for the engine platform without network access. Otherwise it downloads pinned wheels from PyPI. On macOS or Linux, `install --register` links the command into `~/.local/bin` and the three skill files into `~/.agents/skills/feature-atlas`. It refuses collisions. Ensure the directory is on PATH. On Windows `--register` copies the skill files without changing PATH. Give your harness the absolute path to run.py as described in the [Windows guide](windows/README.md). Skill discovery and permission to run a local command depend on the harness.

The lock contains the wheels used by this structural adapter, not the full upstream Graphify CLI. `pip check` reports omitted dependencies of the full distribution; use the Atlas tests below to verify this subset. The adapter targets [Graphify v0.9.127](https://github.com/Graphify-Labs/graphify/releases/tag/v0.9.127), commit `0d369afe6710eb9dd22366fcca1ee28024083235`; its package name on [PyPI](https://pypi.org/project/graphifyy/0.9.127/) is `graphifyy`. This repository does not vendor upstream code or wheels. Keep this environment separate from the project you inspect. If the tool checkout moves, recreate the virtual environment.

## Installing from a directory

The standalone [agent skill](../skills/feature-atlas/) contains the instructions, license and Arabic reference. An agent that already has a trusted CLI can load it through a directory.

```sh
npx skills add H0777/feature-atlas --skill feature-atlas
```

For this route, install the engine from the full checkout without `--register` and tell the agent the absolute path of `feature-atlas/bin/feature-atlas` or the Windows launcher. Without the engine the agent can read the guide but cannot run queries. To install both together on macOS or Linux, use the checkout installer with `--register` instead.

**Updating from 0.3.0** — The descriptor moved to `skills/feature-atlas/SKILL.md`. If you used the previous `--register`, check whether the existing symlinks still point at the old checkout or its old skill location. The installer refuses to replace unrelated files. You can run the new CLI without registration while reviewing those links.

## Try the booking example

```sh
"$ATLAS" check  --root "$DEMO"
"$ATLAS" trace  --root "$DEMO" --feature confirm-booking --scope src --analyzer auto --mermaid
"$ATLAS" impact --root "$DEMO" --file src/notices.py --scope src --analyzer auto
"$ATLAS" search --root "$DEMO" --query 'تأكيد' --scope src --analyzer auto
"$ATLAS" trace  --root "$DEMO" --feature confirm-booking --scope src --analyzer auto --bindings feature-atlas-symbols.json --format html
```

`check` reports project `atlas-demo`, revision `3`. The trace connects `confirm_booking()` (defined at `src/booking.py:3`, call at line 4) to `send_notice()` at `src/notices.py:1`. For a change to `src/notices.py`, the three relevant `impact` fields are:

```json
{"direct_features":["notice-delivery"],"one_hop_features":["confirm-booking"],"product_dependents":["reminder-plan"]}
```

These commands do not change the example. `reminder-plan` stays `planned`; `acceptance_proven` is `false`. A call in the graph is not proof that a notification was delivered. The JSON `result.mermaid` field contains the optional diagram; no diagram file is created.

## Review and recovery

With `--analyzer auto`, Python labels this call `INFERRED`. Without that option Graphify can report `EXTRACTED`. The labels reflect how a backend obtained a link. Neither proves runtime execution. `graph.call_confidence` counts calls across the indexed scope. Passing `--bindings feature-atlas-targets.json` to `impact` makes both features direct because that example explicitly binds both to the sender.

Feature Atlas 0.9.0 includes a [discoverable skill](../skills/feature-atlas/SKILL.md). Install its `SKILL.md`, `LICENSE` and `references/usage-ar.md` together, and point the trusted user-local launcher at a separate tool checkout with its own virtual environment. Run `"$ATLAS" --version` and `"$ATLAS" doctor`. Doctor checks the host, worker confinement in a child process, pins, local skill version and optional Dart availability. It exits nonzero for a failed core check. It never inspects the target project.

```sh
"$ATLAS" health --root "$DEMO" --scope src --analyzer auto --bindings feature-atlas-targets.json
"$ATLAS" trace --root "$DEMO" --scope src --analyzer auto --feature confirm-booking --bindings feature-atlas-targets.json --mermaid
"$ATLAS" impact --root "$DEMO" --scope src --analyzer auto --file src/notices.py --depth 3
```

The [version 2 example](../examples/booking/feature-atlas-targets.json) intentionally binds confirmation to **both** functions. Pass that file only when this interpretation is intended. Repeat `{"feature":"id","file":"src/a.py"}` or include `label`, `kind` and `line` together for an exact target. The primary map path is included automatically when no binding names it. One sidecar supports up to 500 rows and 64 KiB. Version 1 keeps its single-symbol primary-file contract. A moved line produces a suggestion, never an automatic match. In exact impact mode, stale features stay in a separate candidate list and their imported tests remain visible.

`impact --depth 1` is the default. Select 2–5 for deeper bidirectional structural paths. `impact_paths` gives a shortest path to each displayed candidate with original edge directions, relations and confidence. A product dependency is separate. For `impact --diff` and `health`, page with `--limit 20 --offset 0`, then use `next_offset`. The diff candidate count and test selection cover all eligible changed paths. A test plan prioritizes reported failures and identifies structurally linked test files by path convention. No evidence in the selected scope does not imply that tests do not exist.

Use `health` to see missing primary sources, out-of-scope files, stale bindings, planned records and unverified test status. To compare before and after, save a fresh private snapshot under the approved project root, then use the same checkout, map, scopes, engine and bindings selection. The snapshot holds feature IDs, issue names and hashes. It is an unverified comparison input. The scope fingerprint includes all selected code, while per-feature changes use recorded targets.

```sh
( set -C; umask 077; "$ATLAS" health --root "$PWD" --scope src --snapshot > before.json )
"$ATLAS" health --root "$PWD" --scope src --baseline before.json --format html
```

`read`, `trace` and diagnostic queries keep working if a recorded source is missing. They flag affected IDs. `check`, normal writes, path protection and history validation remain strict. For example, if a writer has verified that `src/notices.py` moved to `src/dispatch.py`, preview an explicit feature-to-path mapping:

```sh
printf '%s\n' '{"notice-delivery":"src/dispatch.py"}' | "$ATLAS" repair --root "$PWD" --scope src
```

Use project and map flags where no approved binding exists. The preview cannot change the map. Only a designated writer may repeat the same request with `--writer-approved --expect TOKEN` from a fresh `read`. Provide all affected feature IDs in one JSON object (16 KiB maximum). Each destination must be indexed in scope. The single map write appends a revision for each changed record and leaves separate symbol files untouched. Review those bindings before running `check` and `health`. Where a source cannot be replaced, keep the diagnostic result and reconcile the record with the owner. Never infer replacement identity from a candidate filename.

## Edit the map in a diagram

Not part of the 0.9.0 release. `editor` prints a self-contained offline page for an initialized map. `--scope` adds the mapped files and the calls and imports between them as a read-only layer, `--bindings` narrows the recorded symbols and `--ui-language ar` gives a right-to-left page.

```sh
"$ATLAS" editor --root "$DEMO" --scope src --analyzer auto > map-editor.html
"$ATLAS" apply-changes --root "$DEMO" --input - < ~/Downloads/atlas-demo-map-changes.json
```

The page holds no write token and its content security policy blocks all network access. It exports a proposal: each edited record together with the version the page started from. `apply-changes` runs every native map check without writing. With `--writer-approved --expect TOKEN` it appends one history revision per changed record in a single publication.

- A record that changed after the page opened refuses the whole batch. Changes to other records do not.
- A new or different source path needs `--scope` with that file indexed, as `sync` does.
- Feature IDs stay fixed and saved features cannot be removed. The v1 map requires at least one link per record, and new features cannot link to each other in a loop within one batch.
- Positions are written to `feature-atlas-layout.json` after the map. A failure there is reported in `layout.status` and leaves the map result in place. Atlas never replaces a link or a file that is not its own layout.

## Committed changes and exact symbols

For an **approved Git checkout whose `--root` is the Git root**, `impact --diff BASE..HEAD --scope src` reports eligible changed source paths and their *possible* impact. It uses two local commits; it does not fetch, run the code, or analyze uncommitted edits. Selected source bytes are hashed locally and compared with the committed `HEAD` tree without `git status` or clean filters; a mismatch fails the request. An actively changing checkout cannot be made atomic by repeated verification; do not edit it during a query. Deleted/renamed paths have no historical graph; Atlas lists any missing primary references in `map.missing_sources`. Excluded paths are counted without revealing their names. The `--limit` option can omit changed-file entries; inspect `omitted_file_count`. This is a current-graph analysis, not a historical call graph or a test result.

The original map records a source **file**. For an exact symbol, add a separate, explicitly selected JSON sidecar in the checkout root, as in [`examples/booking/feature-atlas-symbols.json`](../examples/booking/feature-atlas-symbols.json), then use `trace --bindings feature-atlas-symbols.json --scope src`. An entry specifies `feature`, `file`, `label`, `kind`, and starting `line`. If the exact symbol disappears or becomes ambiguous, Atlas reports `symbol_not_found_in_scope` and does not fall back to every symbol in the file. `impact --file src/booking.py --symbol 'confirm_booking()' --line 3 --bindings feature-atlas-symbols.json --scope src` distinguishes exact bound features from unbound file-level possibilities. A *file* diff cannot establish which symbol's behavior changed.

## Test report and offline output

`--test-results relative/report.json` is optional for `trace`, `impact` and `health` with an approved code scope. The report is **imported, not executed or certified**; its `scope_fingerprint` and `checkout_id` must equal the values from a fresh `index --scope ...` for that checkout. The schema is `{"version":1,"scope_fingerprint":"<64 hex>","checkout_id":"<64 hex>","runs":[{"feature":"confirm-booking","test":"test_confirmation","status":"passed","file":"src/test_booking.py"}]}`. Replace both placeholders with exact values, supply a single-link regular JSON file, and keep test names free of secrets. `passed`, `failed`, and `skipped` are reported separately, including zero results; for `impact --diff`, report counts consider all eligible changed files even when `--limit` hides some entries. **`--limit` bounds impact displays, not `test_evidence.features`: all related imported test runs (up to the report's 500-run cap) remain visible so failures are not hidden.** In exact-symbol queries, unbound file/neighbor candidates are related with their uncertainty retained, not treated as exact bindings. No status changes `acceptance_proven: false`. The test file name is a reported reference, not proof that Atlas opened or ran it.

JSON is the default stdout format. Add `--format html` to `trace`, `health` or `impact` for a local, escaped, script-free HTML view on stdout; write it only to an owner-approved destination if needed. The [validation workflow](../.github/workflows/validation.yml) uses synthetic projects on both architectures of macOS and Linux and tests the Windows ZIP natively and through WSL 2. See the [0.8.0 changes and validation plan](../docs/validation-0.8.0.md).

## Use a different project

Point the trusted launcher at one **physical, nonsymlinked checkout** using `--root`. Repeat `--scope` only for approved source files or directories relative to that root. You can `index` without initializing a product map. `trace` or `search` without `--scope` consults only the product layer; it does not establish that the code contains no matching symbols.

Choose an existing map explicitly with `--project ID --map relative/file.md`, or place an owner-approved `feature-atlas.json` in the project root:

```json
{"version":1,"project":"demo","map":"FEATURES.md"}
```

| Commands | Purpose |
| --- | --- |
| `read`, `check` | Read the revision and the checkout-bound write token; `check` requires an initialized map. |
| `index`, `search` | Build or reuse a scoped code index; search keeps product, anchor and code matches separate. |
| `trace`, `impact` | Follow recorded-file or code relationships, keeping possible impact distinct from tested behavior. |
| `init`, `apply`, `sync` | Designated writer only. Supply `--writer-approved --expect TOKEN` from a fresh Atlas `read`. `apply` and `sync` take one full product record on stdin. `sync` for a `source` record needs a scope containing the evidence file. |

The original map CLI and Atlas share the Markdown format, **not write tokens**. An Atlas token is bound to the project, checkout, path and current file contents; neither the native digest nor the literal `missing` is an Atlas write token. Do not retry writes blindly. If Atlas reports `scope_changed_after_write`, the map was saved and verified; recheck the checkout and run `trace`, not `sync`. Never remove a foreign writer lock.

## Optional design workflow

Use `feature-atlas design catalog` to list roles, host adapters, stages and drift checks. The [design guide](references/design.md) walks through the booking fixture, session isolation, human decisions, snapshots, imported test evidence and the host API. Ordinary trace and impact commands do not require design documents.

## Language plugins

For scoped code queries, add `--analyzer auto` to select installed language plugins by file extension. See `doctor` for availability. Use repeated named options such as `--analyzer python --analyzer java` for a subset. Other supported files keep Graphify extraction. The [plugin guide](references/plugins.md) covers all nine languages, resolution limits, caches and extending the registry.

## Analysis limits

- A recorded source file is a starting point, not a claim that every symbol in it implements the feature. Missing edges do not rule out impact, especially across unselected files or dynamic calls.
- Extracts Python, JavaScript/TypeScript, Java, Go, Rust, Swift and Kotlin in the supported scope. Dart defaults to Graphify regex extraction. Build the [optional local Dart analyzer](dart/README.md) and use `--dart-analyzer` for resolved calls, adding `--dart-package NAME` for local package imports. Inspect warnings even on cache hits.
- Up to 64 scopes, 1,000 candidate files, 1 MiB per file and 16 MiB of total input. Narrow the scope instead of including a whole home directory, backups, exports or customer data. Filename/content filters are not proof that a source file is free of secrets.
- Derived facts stay under `~/.cache/feature-atlas/v1/`. Check `files_reused`, `files_reparsed` and `rebuild_strategy` (full_scope, incremental, verified_cache_reuse). Atlas hashes the selection, reuses eligible unchanged parses and recomputes cross-file links. Changes to the file list or engine invalidate reusable facts. Partial parses, unusual metadata, JS/TS and semantic Dart units may require reanalysis. No speedup is guaranteed. Keep projects with different trust boundaries in separate OS accounts. Processes sharing an account share its file access.

### Recover interrupted indexing

Atlas stores each graph under private directories (0700) with owner-only files (0600). A cache miss creates a temporary read-only source tree (0500 directories and 0400 files). Before copying source, the indexer starts a cleanup process in its own session. The process holds the same cache lock and removes the temporary tree when the indexer dies, even on a forced termination.

Power loss or the loss of both processes can still leave files behind. Run `feature-atlas cleanup` from the trusted installation to recover abandoned stages across this account's cache, including older versions. No project path is needed. It skips busy entries, leaves cached graphs and maps intact, and reports `removed`, `busy` and `failed`. Retry busy entries later. A failure returns a nonzero status. Never delete a live lock. The next lookup of an affected scope also recovers its stage under lock.

## Run the tests

From the repository root, after the setup above:

```sh
python3 -IB scripts/test_map.py
feature-atlas/venv/bin/python -IB -m unittest discover -s feature-atlas/lib -p 'test_*.py'
```

The tests use synthetic data, the pinned parser and the repository's launcher. They do not deploy an application or verify delivery of a notification.
