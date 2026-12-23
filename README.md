# Feature Atlas

Trace a feature from a Markdown decision to the code that implements it. Start from a changed file to see which features to review and why.

[العربية](README.ar.md) · [Try the demo](#try-the-map-first) · [Set up code analysis](feature-atlas/README.md#set-up-a-trusted-tool-checkout) · [Agent skill](skills/feature-atlas/SKILL.md) · [0.10.1 map compatibility](compat/README.md) · [Releases](https://github.com/H0777/feature-atlas/releases)

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/brand/trace-f-cover.svg">
  <source media="(max-width: 640px)" srcset="docs/brand/trace-f-cover-compact.svg">
  <img src="docs/demo/feature-atlas-en.gif" alt="Feature Atlas traces booking confirmation to send_notice(), finds two affected features and suggests tests.">
</picture>

**[Watch the 18-second demo](https://github.com/H0777/feature-atlas/releases/download/v0.3.1/feature-atlas-en.mp4)** · [Reproduce it](docs/demo/README.md) · [MIT license](LICENSE)

**If `src/notices.py` changes, what should you review?** The booking example gives three different reasons a feature might show up:

- **Start with `notice-delivery`.** Its [product record](examples/booking/FEATURES.md) names the changed file.
- **Check `confirm-booking` next.** Its [`confirm_booking()` function](examples/booking/src/booking.py#L3-L4) calls `send_notice()` in that file.
- **Keep `reminder-plan` separate.** It links to booking only in the product map. It's still a plan, not another implemented caller.

## How Feature Atlas helps reduce AI hallucinations

Ask an agent, “Does confirming a booking deliver a notification?” The strongest answer supported by this example is narrower than the question.

> I found a call to `send_notice()` at [booking.py, line 4](examples/booking/src/booking.py#L4). The [implementation](examples/booking/src/notices.py#L1-L2) returns `True`. I have no evidence of delivery to a recipient. The reminder is still a plan. I have no test report for this checkout.

The [agent instructions](skills/feature-atlas/SKILL.md) ask models to cite the exact source and scope, distinguish inference from observed code, and state what remains unknown. Try removing the call in a private copy and repeating the analysis. A model relying on the feature name or an old map might repeat its earlier answer. A fresh analysis can show the missing link.

[See the evidence checks and counterexamples](docs/grounded-answers.md). Use [draft auditing and paired model scoring](docs/validation-0.8.0.md) to check explicit claims and measure answer quality separately from graph accuracy.

## Try the map first

The Feature Atlas map records decisions, feature links and their revision history in Markdown. Try it with Python 3.9 or newer. The demo uses only the standard library.

```sh
git clone https://github.com/H0777/feature-atlas.git
cd feature-atlas
python3 examples/demo.py
```

Look for `visit-reminder` under both `@BOOKING` and `@NOTICES` in `incoming`: either link leads back to the planned reminder. The demo prints the map, diagram and history from a temporary project without changing your checkout. [Use a map in your own project](#keep-a-map-in-your-project), or run the map's own tests with `python3 scripts/test_map.py`.

## Install the agent skill

The [Feature Atlas skill](skills/feature-atlas/SKILL.md) teaches a coding agent to trace a feature, assess a change and suggest tests. Keep the entire trusted checkout outside the project you plan to inspect. The installer also needs the map engine and the booking example.

[Verify the archive and its signed provenance](feature-atlas/README.md#verify-the-release) before extracting it or running the installer. On macOS or glibc Linux, use 64-bit CPython 3.14 with the GIL enabled. From the repository root run the following.

```sh
python3.14 -IB feature-atlas/run.py install --check
python3.14 -IB feature-atlas/run.py install
python3.14 -IB feature-atlas/run.py doctor
```

**Windows x64** runs directly from PowerShell without WSL. Use the Windows ZIP and standard 64-bit CPython 3.12.6 or later in the 3.12 series, 3.13 or 3.14. From the extracted release root run

```powershell
py -3 -IB .\feature-atlas\run.py install
py -3 -IB .\feature-atlas\run.py doctor
py -3 -IB .\feature-atlas\run.py trace --root .\examples\booking --scope src --analyzer auto --feature confirm-booking
```

Add `--register` to the Windows install command to copy the skill to `%USERPROFILE%\.agents\skills\feature-atlas`. See [native setup and the optional WSL 2 bridge](feature-atlas/windows/README.md).

Use the absolute launcher path in the verified tool directory. On macOS and Linux only add `--register` to the install command if you want persistent command and skill links. [Review links, project permissions and cleanup](docs/safe-setup.md) before use. See [setup and isolation requirements](feature-atlas/README.md#set-up-a-trusted-tool-checkout).

**Already have the CLI?** You can install just the instructions with the [Skills CLI](https://github.com/vercel-labs/skills). Use this as an alternative to `--register` and give the agent the trusted launcher's absolute path.

```sh
npx skills add H0777/feature-atlas --skill feature-atlas
```

Try asking your agent, “If I edit `src/notices.py` in the booking example, which features should I retest? Separate direct links, calls and planned features.”

**[0.8.0](docs/validation-0.8.0.md)** adds optional bilingual draft checks, evidence-bound suggestions and a multi-arm answer benchmark. Try `audit --suggest` on [the booking example](docs/validation-0.8.0.md#try-it).

The previous **0.5.0** release was tested on macOS and Linux with ARM64 and x86_64 processors, and on Windows Server 2025 with Ubuntu under WSL 2. See [platform and agent test coverage](docs/validation-0.5.0.md).

## Trace a feature into code, or start from a file

After setup run these commands from the repository root in a POSIX shell.

```sh
ATLAS=./feature-atlas/bin/feature-atlas
DEMO=examples/booking

"$ATLAS" trace --root "$DEMO" --feature confirm-booking --scope src --analyzer auto \
  --bindings feature-atlas-symbols.json
"$ATLAS" impact --root "$DEMO" --file src/notices.py --scope src --analyzer auto
```

`--scope src` limits code analysis to the example's `src` directory. Atlas reads those files without running them.

- `trace` follows `confirm-booking` from its map record into `src/booking.py`. The [binding](examples/booking/feature-atlas-symbols.json) picks out `confirm_booking()` on line 3. Without it, the record tells you which file to open, not which function implements the feature.
- `impact` starts at the changed file. In the [four fields from this query](docs/booking-impact.json), `direct_features` names notice delivery, `one_hop_features` picks up the booking caller, and `product_dependents` lists the planned reminder. `acceptance_proven` is `false`: the [example sender](examples/booking/src/notices.py) returns `True` without delivering anything.

### Read an offline report

`trace` and `impact` print JSON to standard output (`stdout`) by default. Add `--format html` to print a script-free HTML page instead. For the **file impact** above, in the same shell:

```sh
"$ATLAS" impact --root "$DEMO" --file src/notices.py --scope src --analyzer auto --format html
```

Append `> impact.html` only if you intend to create or overwrite that file. The preview below shows the **feature trace** instead: add `--format html` to the `trace` command above to see it.

![Feature Atlas trace for confirm-booking, showing src/booking.py, its link to notice-delivery and the incoming reminder-plan link](docs/report-preview.png)

### Optional design reviews

Start with `feature-atlas design catalog`. [Try the booking walkthrough](feature-atlas/references/design.md) to draft a specification, compare an independent review with the original requirements and check expected calls against the current graph. Existing queries remain independent. Review tasks require a host with fresh sessions.

### Language plugins in Feature Atlas 0.4.0

Try `"$ATLAS" trace --root "$DEMO" --scope src --feature confirm-booking --analyzer auto`. Nine language adapters share one graph. The [plugin guide](feature-atlas/references/plugins.md) lists coverage, limitations and the steps to add a language.

### Feature Atlas 0.3.2

Release archives now have signed build provenance. A separate process removes temporary source copies if indexing stops unexpectedly. After a power loss, use [cleanup](feature-atlas/README.md#recover-interrupted-indexing) to recover abandoned stages.

Use `"$ATLAS" doctor` to check the installation. Run `"$ATLAS" health --root "$DEMO" --scope src --analyzer auto --bindings feature-atlas-targets.json` to inspect multiple targets per feature. See the [skill](skills/feature-atlas/SKILL.md) and [review guide](feature-atlas/README.md#review-and-recovery) for change paths, test planning, snapshots, moved-file repair and the optional [Dart analyzer](feature-atlas/dart/README.md).

### Other review tasks

- **Review a branch:** `impact --diff BASE..HEAD` compares two local commits and looks up changed paths in the **current** graph. Use the Git root and a selected source scope that matches `HEAD`; deleted files have no historical call graph here.
- **Bring test results to a review:** `--test-results` imports a matching report. Atlas doesn't run or certify those tests, even if a row says `passed`.
- **Explore code without a map:** `index` can index a selected scope on its own. Without `--scope`, `search` and `trace` consult only the product map.

Choose only source files or directories you're authorized to inspect. A missing edge doesn't rule out impact. Atlas reuses eligible file parses after an edit, then resolves links across the selected scope. The [validation workflow](.github/workflows/validation.yml) tests Windows x64 on three Python releases, four Linux and macOS builds and the optional WSL 2 bridge. The [Atlas guide](feature-atlas/README.md) covers parser limits, exact-symbol lookups and Mermaid diagrams.

## Edit the map in a diagram

See the whole feature map on one page, arrange and edit it, then save the edits after reviewing them. `editor` and `apply-changes` are new in 0.10.0.

![Map editor showing features, their links, the mapped code files and the panel for the selected feature](docs/editor-preview-en.jpg)

### 1. Create the page

```sh
"$ATLAS" editor --root "$DEMO" --scope src --analyzer auto > map-editor.html
```

Open `map-editor.html` in a browser. It works offline, cannot write to the project and holds no write token. The optional `--scope` adds a read-only layer of code files and the links between them. `--ui-language ar` gives a right-to-left Arabic page.

### 2. Edit on the diagram

| To | Do this |
|---|---|
| Arrange boxes | Drag them, or press Tidy up |
| Change a title, status or source file | Select the box and use the side panel |
| Add a feature | Press + Feature, or double-click an empty spot |
| Add a link | Drag the purple dot to another box |
| Remove a link | Select the line, then Remove link |
| Step back | Undo and Redo |

### 3. Review and download

Press Review and save. The page lists every change, points out what the map would reject and downloads a changes file.

### 4. Preview, then save

```sh
"$ATLAS" apply-changes --root "$DEMO" --input - < ~/Downloads/atlas-demo-map-changes.json
```

This preview writes nothing. To save, take `token` from `read` and repeat with the same file.

```sh
"$ATLAS" read --root "$DEMO"
"$ATLAS" apply-changes --root "$DEMO" --writer-approved --expect "$TOKEN" --input - < ~/Downloads/atlas-demo-map-changes.json
```

- The batch is saved whole or not at all, with one history revision per changed record.
- A record that somebody else changed after the page opened refuses the save.
- A new source path needs a `--scope` that contains the file.
- Box positions go to `feature-atlas-layout.json`, outside the map history.
- On Windows PowerShell, copy the changes file into the project and pass its name, `--input atlas-demo-map-changes.json`. Piping it can damage non-English text.

**Limits of this version:** saved features cannot be deleted or have their ID changed, and every feature needs at least one link. See the [details](feature-atlas/README.md#edit-the-map-in-a-diagram).

## Keep a map in your project

Feature Atlas also handles `living-feature-map` v1 maps in place. Keep the same project ID, path, history and markers. For optional updates during a task, specify `Feature Atlas map updates = in-task`, the ID, path and authorized writer in the project guide. Use `manual` for explicit requests only. See the [agent workflow](skills/feature-atlas/SKILL.md#maintain-a-feature-map-in-the-same-task). The standalone examples below use their own tokens.

From the root of this tool repository, save the path to the map CLI:

```sh
MAP_TOOL="$(pwd -P)/scripts/map.py"
```

In the same shell, switch to the **root of the project that owns the map**. Choose one project ID and one Markdown path. For example, with `demo` and `docs/feature-map.md`:

```sh
python3 "$MAP_TOOL" read --project demo --map docs/feature-map.md
```

`read` doesn't create a file. On an initialized map, `check` validates the map and reports its revision, feature records and reverse links (`incoming`).

<details>
<summary>Designated writer only: initialize a map and record a decision</summary>

Create the parent directory first if needed. Review the `read` result and set `TOKEN` to its exact `token`, not its revision number. With this CLI, use `TOKEN=missing` **only if `read` says the file is missing**. Initializing an existing Markdown file with its current token preserves its prose and baseline diagrams.

```sh
python3 "$MAP_TOOL" init --project demo --map docs/feature-map.md --expect "$TOKEN"
python3 "$MAP_TOOL" read --project demo --map docs/feature-map.md
```

Set `TOKEN` to the token from that new read. This example records planned release notes for the whole project (`@project`). For a feature-specific decision, link to an existing feature ID or baseline anchor instead.

```sh
python3 "$MAP_TOOL" apply --project demo --map docs/feature-map.md --expect "$TOKEN" <<'JSON'
{"id":"release-notes","title":"Project release notes","links":["@project"],"status":"planned"}
JSON
python3 "$MAP_TOOL" check --project demo --map docs/feature-map.md
```

`apply` replaces the whole record for its ID. Keep links you still want; an identical record adds no revision. A `source` record requires a relative `source` path to a real file. That records what you inspected, not acceptance. Keep secrets and personal data out: earlier values stay in the history.

</details>

Atlas uses the same Markdown format but **different write tokens**. Its `init`, `apply` and `sync` require `--writer-approved --expect TOKEN` with a fresh token from Atlas `read` for that checkout, project and map. Don't pass the native map token or `missing`, even for a new map.

Commit the map alongside the change it describes. Use one writer and reread on conflicts. A lock coordinates writers on one filesystem, not copies on different machines. If copies diverge, keep both and reconcile the records. Don't remove another writer's lock or edit the generated history.

The tools don't watch files, push changes or deploy applications. The examples are synthetic. Original project files are licensed under [MIT](LICENSE). Third-party dependencies retain their own licenses.

[Feature Atlas artwork](docs/brand/)
