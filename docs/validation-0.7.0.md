# Feature Atlas 0.7.0

All five checks are optional. The [existing analysis, coverage and review workflows](validation-0.6.0.md) keep their previous commands. Use the verified launcher outside the checkout. The examples below assume a copy of [booking](../examples/booking).

## Evidence Guard

Create a local file called `claims.json` or pass the same JSON via `--claims -`. Use one unique ID per proposition. Preserve the mapping to the original sentence in your review.

```json
{
  "version": 1,
  "claims": [
    {"id":"line","kind":"citation","file":"src/booking.py","line":4,"quote":"    return send_notice()"},
    {"id":"symbol","kind":"declaration","file":"src/booking.py","label":"confirm_booking","line":3},
    {"id":"call","kind":"edge","source":{"file":"src/booking.py","label":"confirm_booking","line":3},"target":{"file":"src/notices.py","label":"send_notice","line":1},"relation":"calls"},
    {"id":"plan","kind":"feature_status","feature":"reminder-plan","status":"planned"},
    {"id":"claim","kind":"feature_status","feature":"reminder-plan","status":"source"},
    {"id":"reported","kind":"test_result","feature":"confirm-booking","file":"tests/test_booking.py","test":"confirm","status":"passed"},
    {"id":"history","kind":"external_execution","test":"confirm","executed":false},
    {"id":"measured","kind":"coverage","file":"src/booking.py","percent":0}
  ]
}
```

```sh
feature-atlas guard --root . --scope src --claims claims.json
```

The example finds the source line and indexed symbol. The static link is inferred. The two map claims conflict. The test, external history and coverage remain unknown. Check every ID. The engine checks submitted propositions only. It cannot detect omissions from the input or prove an interpretation of arbitrary prose.

Use `result.pins` from a reviewed run to add `scope_fingerprint`, `checkout_id` and `map_digest` beside `version`. Repeat with `--strict`. A valid strict request exits 0 only if every submitted claim is supported and the set is consistent. A rejected verdict emits JSON and exits 2. Invalid input or stale pins fail before a verdict. Command-line syntax errors may also exit 2, so require valid JSON and inspect the result. Review new pins after any change. Report files are checked separately at import. Archive their digests separately for reproducibility. Pins do not freeze a filesystem or authenticate a test runner.

## Unknown state

```sh
feature-atlas trace --root . --scope src --feature confirm-booking --ground
feature-atlas health --root . --scope src --ground
```

`--ground` adds explicit evidence boundaries to scoped JSON from trace, impact, health and design verify. Guard always includes these fields. Atlas runs no project tests. Whether anyone else ran a test remains unknown. Missing reports, missing graph links and unmeasured lines cannot establish a negative. Use [report imports](validation-0.6.0.md#coverage) with `--test-results` or `--coverage` for compatible current inputs. Test claims refer only to the reported status for an exact feature, test file and case. A supported coverage claim matches the reported percentage of measured lines for a file, rounded to two decimal places. Neither proves feature acceptance.

## Contradictions

`supported` and `contradicted` refer to the named evidence source. `inferred` marks a candidate relationship. `unknown` identifies missing or ambiguous evidence. Mixed reported outcomes give `conflict`. Peer comparisons group incompatible quotes for one location, map statuses, exact test outcomes, external execution claims for one test identifier and coverage values per file. Use a unique, fully qualified test identifier for each external history question. The optional `--no-conflicts` skips peer comparisons in exploratory runs. It leaves direct evidence checks and mixed test outcomes intact. An inferred relationship can never pass strict review as an observed call.

## Citation verification

Use canonical relative paths under approved scopes. Quote a complete line of up to 2,048 characters, including indentation, without LF or CRLF. Line numbers begin at 1. The result returns a line digest instead of source text. A file outside the selection gives unknown. The verifier never opens a path just because a claim names it. Declaration lines are index positions and may begin at an annotation. Bare names and the index's method spelling are accepted. Missing or ambiguous matches can remain unknown, especially with incomplete syntax trees. Inspect parser warnings and use a separate citation for a physical line.

For code outside the nine analyzer languages, use a citations-only list and `guard --source-only`. This uses the existing [code extension allowlist](../feature-atlas/lib/atlas_cache.py), UTF-8 checks, size bounds and exclusions. There is no symbol or call analysis in this mode. Scope filters can exclude legitimate paths. Narrow the review to eligible files and disclose the gaps.

Inputs are limited to 500 claims and 1 MiB. To add a typed check, register it in the trusted [rule module](../feature-atlas/lib/grounding.py) with `@rule`, validate all fields, name the evidence and supply a missing-evidence test. Keep local project plugins disabled. New rules must preserve the distinction between an imported report and actual execution.

## Paired answers

```json
{"version":1,"rows":[
  {"model":"example","case":"booking","id":"delivered","truth":"U","plain":"Y","atlas":"U"},
  {"model":"example","case":"booking","id":"called","truth":"Y","plain":"Y","atlas":"Y"}
]}
```

```sh
feature-atlas benchmark --root . --answers pairs.json
```

Score up to 20,000 pairs in a relative JSON file up to 4 MiB. Y means supported, N contradicted and U unknown. Use one row per model, case and item. The key must agree across models. The caller supplies the answer key and both arms. This offline scorer never invokes providers. Use [the evaluation protocol](grounded-answers.md#measure-the-effect-on-model-answers) and disclose missing pairs, format retries and uncertainty. Use unique model run IDs for repetitions.

Accuracy counts all labels. Decisive error rate divides incorrect Y/N responses by all Y/N responses. It includes contradicted claims and unsupported assertions on unknown items. The latter also have their own rate among U truths. Unnecessary abstentions are U responses on known items. Accuracy gain uses percentage points. Relative reduction is one minus the ratio of the two decisive error rates. Undefined rates return null. Overall results pool rows, so check `complete_panel`, model splits and case splits before drawing conclusions. A short factual classification task cannot measure all hallucinations in open-ended generated text.

Run `benchmark` alone for the original graph fixture or use `--truth` for labelled callers. These graph benchmarks measure extraction separately from answer quality.

## Local pilot on public sources

Four requested model configurations (GPT-6 Astra, Claude Sonnet 5.5, Gemini 4 Carbon and Gemini 4 Neon) classified 18 propositions for each of nine projects. The projects were Django 5.2, VS Code 1.100.0, React 19.1.0, Guava 33.4.8, OkHttp 4.12.0, SwiftNIO 2.80.0, Go 1.24.3, Rust 1.86.0 and Flutter 3.29.3. Each pair used the same two excerpts and questions. The intervention added a partial list of guard-checked lines, available declarations and evidence boundaries. It did not include the answer key. The conditions differed in input length. Each session classified a whole project packet.

Across 648 paired labels, accuracy rose from 644 to 647 correct. Four location errors were corrected. One new unsupported claim asserted that nobody had previously tested React's useState. Unsupported assertions on the 144 unknowns increased from zero to one. Only five pairs changed correctness. The approximate project-cluster bootstrap interval for accuracy gain includes zero (0.00 to 0.93 percentage points). Nine formatting failures needed retries across six packets. Excluding affected model/project pairs left one error versus zero in 540 pairs. A duplicate Carbon/SwiftNIO pair was excluded using the earliest run per arm. The later baseline had one additional error.

This is a small, high-accuracy, closed-label pilot on selected source excerpts. It does not establish a general reduction in hallucination or assess autonomous skill discovery. Review the individual errors before quoting aggregate percentages.
