# Feature Atlas 0.6.0

The Markdown map, ordinary scoped queries, static HTML and default review roles retain their existing entry points. The commands below opt into extra analysis. Use the verified launcher from outside the project. Run the first examples in a copy of [booking](../examples/booking).

Read [Reducing AI hallucinations](grounded-answers.md) for a claim-by-claim review, a repeatable counterexample and a separate model evaluation protocol.

## 1. Evidence and accuracy

```sh
feature-atlas doctor
feature-atlas benchmark
feature-atlas explain --root . --scope src --feature confirm-booking
feature-atlas impact --root . --scope src --file src/notices.py --direction callers --depth 3 --explain
feature-atlas unresolved --root . --scope src
feature-atlas suggest-bindings --root . --scope src --bindings feature-atlas-symbols.json
```

`callers` follows incoming calls and instantiations. `dependencies` follows outgoing structural relationships. `both` explores either direction. Paths are ranked by distance and the weakest edge at equal distance. Local semantic definitions, Dart analyzer edges and explicit imports can give high confidence. Inferred receivers and syntax matches have weaker evidence. Multi-hop paths are capped at medium. The displayed witness includes call lines when available. The count of internally disjoint shortest paths is a deterministic lower bound, capped at eight paths and 8192 predecessor visits. Direct bindings have zero intervening paths. These are static judgments. No percentage predicts runtime behavior.

Inspect uncertain names in the syntax plugins and review suggested targets manually. External code, reflection, overloaded names and malformed files may leave gaps. Site detail is limited to 12000 sites. The native Dart helper and Graphify do not emit the syntax plugins' full site inventory. An empty diagnostic does not imply complete resolution.

### Measuring a project

Write a reviewed JSON array to `cases.json`. Include the complete expected target set for each caller and relation. Use an empty array for a negative case. `expected_line` independently checks the caller's declaration line. Append `@LINE` to a name to disambiguate it.

```json
[{"from":"src/booking.py#confirm_booking","expected_line":3,"relation":"calls","to":["src/notices.py#send_notice"]}]
```

```sh
feature-atlas benchmark --root . --scope src --truth cases.json
```

Review failures as well as counts. Precision and recall target 95% and 90%. The false discovery target is at most 5% of predicted edges. Binding accuracy targets 98% of cases with expected declaration lines. An empty denominator yields null. Absent or ambiguous callers remain failures. The built-in benchmark checks repeatability with reversed file order and compares an edit against a clean build. Plugins may rebuild their graph during incremental requests.

The local nine-language sample covers 19 files, 28 labelled callers, 30 expected calls, 11 negative callers and 21 labelled declaration lines. During development 0.5.1 found 28 calls and missed two typed factory chains. 0.6.0 found all 30 with zero extra edges and matched 21 lines. This is a small regression corpus. Measure real repositories separately. When the Dart helper is absent its cases appear in `skipped`.

### Optional semantic providers

`--analysis structural` selects local adapters, including the native Dart helper when installed. `--analysis auto` allows a provider fallback with a warning. `--analysis semantic` requires available providers for the selection. This guarantees neither a complete project model nor a definition for every query. Inspect the evidence on each edge. Unconfirmed structural candidates remain visible.

An operator can build the optional [provider image](../feature-atlas/semantic) from a trusted copy of this repository. Building initially requires registry access. Runtime analysis uses a local Unix Docker socket, a local image ID, no pulls, no network, no checkout mounts and a temporary filesystem. Only selected source text and requests are passed to the worker. Use a trusted Docker host and image. Never allow an analyzed project to select either.

```sh
docker build -t atlas-lsp:0.6.0 feature-atlas/semantic
IMAGE=$(docker image inspect --format '{{.Id}}' atlas-lsp:0.6.0)
feature-atlas explain --root examples/booking --scope src --file src/notices.py --analysis semantic --semantic-image "$IMAGE"
```

The image includes Pyright and TypeScript Language Server for Python, TypeScript and JavaScript. For Go, Java, Kotlin, Rust and Swift the registry defines experimental adapters for gopls, jdtls, kotlin-language-server, rust-analyzer and sourcekit-lsp. Supply your own compatible trusted Python 3 image with these commands. The [optional provider workflow](../.github/workflows/providers.yml) builds test images and checks exact local definitions against real servers on small synthetic sources. Rust uses standalone crate roots with build scripts and procedural macros disabled. Java stores its workspace and user configuration in temporary storage. Missing project manifests, SDKs, build output or package resolution can limit results. A local Dart helper is separate. The stdio client requests UTF-16 definitions for at most 1024 sites. Only unique, exact local declaration coordinates can confirm an edge. Add trusted providers in `lib/semantic.py` alongside syntax plugins in `lib/analyzers.py`.

## 2. Revisions and imported evidence

Run from a Git root with a current map and approved scopes.

```sh
feature-atlas impact --root . --scope src --diff main..HEAD --semantic --explain
feature-atlas impact --root . --scope src --staged --direction callers --explain
feature-atlas impact --root . --scope src --working-tree --explain
```

The first compares committed blobs. The other two compare HEAD with the index or live eligible files, including untracked files in the working tree. Both sides use today's product map and optional bindings. The ordinary `--diff` workflow is unchanged. The comparison flag `--semantic` is independent of language servers. No build, Git checkout or source filter is required. Inspect the before and after callers of removed functions. Use `--offset` with `next_offset` for files or `next_edit_offset` for symbol and edge changes.

Body and signature comparisons use source hashes where the syntax plugin provides a body and the declaration fits 64 KiB. Formatting alone can change the hash. A unique equal body across a deletion and addition is a possible move or rename. Review overloads manually. Call deltas use file, owner and symbol labels. Dart, Graphify and unsupported bodies may only have file or edge differences. Compatibility remains unproven.

### Coverage

Run `feature-atlas index --root . --scope src --scope tests --analyzer auto` first. Use its `map.checkout_id` and `graph.fingerprint` in a manifest relative to the project root. Repeat the same scopes and analysis options. Substitute each raw file's SHA-256 digest. The optional path mapping uses exact keys from the report.

```json
{
  "version": 1,
  "checkout_id": "<checkout id>",
  "scope_fingerprint": "<fingerprint>",
  "reports": [
    {"format":"lcov","file":"report.info","sha256":"<hex>","paths":{"lib/notices.py":"src/notices.py"}},
    {"format":"junit","file":"suite.xml","sha256":"<hex>","feature":"confirm-booking","test_file":"tests/test_booking.py"}
  ]
}
```

```sh
feature-atlas health --root . --scope src --scope tests --analyzer auto --coverage reports.json
```

Use current evidence with trace, single-file impact, health or design verify. Revision comparisons keep current test evidence separate. Formats include `lcov`, `flutter` (LCOV), `coverage.py` JSON, `istanbul` JSON statement starts, `jacoco` and `cobertura` XML, `go` text profiles and `junit` XML. Go block spans approximate line coverage. Hits merge by union. Unmeasured files stay unknown. JUnit uses a declared feature per report and a scoped file per test or a default test file. Imported evidence does not establish when tests ran or certify any criterion. Limits include 16 reports, 4 MiB each, 16 MiB combined, 250000 line observations and 500 JUnit cases. Register new line readers in `lib/coverage_import.py`.

## 3. Review and exploration

[Design planning](../feature-atlas/references/design.md#optional-planning-and-evidence) supports seven review roles, seven host adapters, direct-predecessor checks, advisory changed sections, session and byte budgets, grouped findings and potential conflicts. The CLI prepares work locally. It never sends a review request. Full review, human approval and test evidence remain distinct.

```sh
feature-atlas impact --root . --scope src --file src/notices.py --format interactive --ui-language ar
```

Save stdout to an approved private HTML file. Choose `en` or `ar`. Search and navigate the scoped graph, inspect before and after paths, filter by language or strength, and review tests and gaps. The self-contained page uses a hash-restricted script, no external assets and no network requests. It contains project metadata and labels. The page has a 16 MiB embedded data limit. Static `--format html` remains script-free.

## Reproduction

After [installing](../feature-atlas/README.md), run the [validation workflow](../.github/workflows/validation.yml) commands. These cover the map, packaging, Windows bridge, library, optional evidence tests and benchmark. Native Windows with WSL 2 and Intel macOS require their own runners. A successful Linux guest test alone does not establish native Windows behavior. Public release attestations are separate from local development archives.
