# Feature Atlas 0.8.0

[Arabic walkthrough](../feature-atlas/references/usage-ar.md#تدقيق-الإجابات-في-080) · [0.7.0 typed claims](validation-0.7.0.md) · [Evidence boundaries](grounded-answers.md)

Answer review is opt-in. Existing `guard`, map, graph, design and version 1 benchmark requests retain their original interfaces. No model account, new dependency, network call, commit or project-side plugin is required for the new commands.

## Try it

Use a trusted 0.8.0 launcher outside the selected checkout. Start in [examples/booking](../examples/booking) with permission to read `src`. Change the project root, scopes and explicit analysis options together when applying the example elsewhere.

```sh
printf '%s\n' '{"version":1,"draft":"src/notices.py:1 send_notice returns True. Delivery always succeeds."}' |
  feature-atlas audit --root . --scope src --input -
```

The first statement describes a literal return expression. The second requires evidence beyond this scope. To start with evidence and recheck a proposed statement locally, use the following Python example with a verified launcher path in `ATLAS`.

```python
import json, os, subprocess
cmd = [os.environ["ATLAS"], "audit", "--root", ".", "--scope", "src",
       "--mode", "strict", "--input", "-"]
def check(payload, *options):
    result = subprocess.run(cmd + list(options), input=json.dumps(payload), text=True,
                            stdout=subprocess.PIPE)
    if result.returncode not in (0, 2):
        raise RuntimeError("Invalid or stale request")
    return json.loads(result.stdout)["result"]

selection = {"version": 1, "targets": [{"file": "src/notices.py", "line": 1}]}
packet = check(selection, "--suggest")
draft = "\n".join(packet["suggestions"])
assert draft
checked = check(dict(selection, draft=draft, packet_id=packet["packet_id"]))
assert checked["all_supported"]
print(draft, checked["coverage"])
```

### Stage 1 · Find and bind claims

1. **Extract claims.** `audit` accepts a root-relative JSON file or stdin. It segments Arabic and English text with offsets in Unicode code points. Unknown wording stays visible as `unchecked` or `unknown`. Rules are conservative and cannot enumerate every factual assertion in free prose. The denominator counts segments, including unrecognized ones. Text is bounded to 32 KiB and 160 units. Evidence selection is also limited to 160 entries.
2. **Draft from evidence.** Preserve the selected `targets` and `subjects`. Each target requires `file` and `line` and may include `label`. If omitted, selections are inferred from recognized claims within the approved scope. `--suggest` proposes statements that survive the same verifier. `--ui-language ar` selects Arabic suggestions. Raw excerpts and draft spans require `--include-lines`. Check for sensitive data first. Source lines are limited to 2,048 bytes each and 64 KiB in total. The engine can return fewer suggestions than targets. A supported excerpt alone may omit the answer to the question.

Use one statement per line. Append its full `[E-…]` reference before final punctuation. Supported forms include `src/booking.py:3 declares confirm_booking`, `src/booking.py:4 = "    return send_notice()"`, `src/notices.py:1 contains send_notice` and `src/notices.py:1 send_notice returns True`. Quoted lines are JSON strings and retain indentation. The final newline is excluded. A call such as `src/booking.py:3 confirm_booking calls send_notice` can receive an inferred verdict.

Optional report subjects include `["feature_status","reminder-plan"]`, `["test_result","confirm-booking","tests/test_demo.py","sample"]` and `["coverage","src/booking.py"]`. Example claims are `Feature reminder-plan is planned`, `Report confirm-booking tests/test_demo.py sample passed` and `Coverage src/booking.py 75%`. Supply matching `--test-results` or `--coverage` explicitly. Use the audit's own `result.memory.pins.checkout` and `scope` when preparing an import. Changing analyzer options can change the fingerprint. Only the imported statement can be supported. Reports remain unverified.

### Stage 2 · Challenge the answer

3. **Inspect implementation evidence.** Optional syntax observations include branches, writes, call and return sites, simple assignment-to-return candidates, possible constant stubs, implementations and static paths up to three hops. Each list is bounded. Eight Tree-sitter adapters expose syntax observations where their grammar permits. Native Dart recognizes a narrow single-line constant pattern. Other backends can supply locations without these facts. A syntactic match does not model dynamic dispatch, path feasibility, effects, capture or runtime success. Review graph warnings before interpreting missing evidence.
4. **Challenge negatives and contradictions.** A missing symbol, execution log or test does not establish absence. Absolute or runtime claims without a direct rule remain unresolved. Incompatible quoted lines, literal results or subject values receive conflict groups. Imported mixed results also block acceptance.
5. **Request independent review.** `deep` prepares tasks for `evidence`, `contradiction`, `hallucination` and `completeness`. For example add `"review":{"harness":"generic","roles":["evidence","hallucination"],"max_sessions":4,"max_rounds":2,"max_bytes":262144}`. Handoffs contain the draft, evidence, offsets and claim IDs even when raw source lines are off. Do not forward them without authorization. A trusted harness must enforce isolation. Re-submit the same request with `review.responses` containing one object per reviewer with `role`, `review_id`, unique `session`, `fresh:true` and `findings`. Findings contain `claim` (a claim ID or `*`) and `reason`. The caller attests freshness. A review cannot override the deterministic checks.
6. **Refresh evidence.** Pass the prior `result.memory` as `memory` on a new selection to compare checkout, Git HEAD when present, scope, map, reports and analysis policy. The packet is rebuilt every time. Affected source IDs include known outgoing file dependencies. Unrelated source IDs may survive a packet change. Never approve an old packet after a change. The memory digest is a consistency check, not an authenticity signature. No answer history is saved automatically.

| Mode | Behavior |
| --- | --- |
| `basic` | Extract and match claims with flow collection disabled |
| `balanced` | Default diagnostic report including available flow evidence |
| `strict` | Require a current packet and direct, conflict-free bindings on every draft unit |
| `deep` | Apply strict checks plus all selected reviews with no findings |

A packet-only request exits 0 on success. A reviewed draft in strict or deep mode exits 2 with JSON if checks are incomplete. Invalid input, a stale packet or a changed scope fails with exit 1. Always check `draft_checked` and `all_supported`. Neither field grants product acceptance.

### Stage 3 · Measure outcomes

7. **Show evidence coverage.** `extraction_coverage` counts recognized segments, including recognized risk language. `binding_rate` measures valid bindings. `direct_coverage` counts conflict-free, directly supported bound units over all units. `citation_support_rate` uses cited units as its denominator. Empty denominators return null. These are descriptive ratios. No calibrated probability of truth is available.
8. **Compare matched model answers.** Run `feature-atlas benchmark --root . --answers panel.json` on previously collected answers. The version 2 schema accepts two to eight named arms, up to 20,000 rows within 4 MiB and no duplicate model/trial/case/item key.

```json
{"version":2,"baseline":"plain","rows":[
  {"case":"booking","model":"example","trial":"1","id":"delivery",
   "category":"effect","lang":"en","truth":"U",
   "answers":{"plain":"Y","v7":"U","v8":"U","deep":"U"}}
]}
```

Y means supported, N contradicted and U insufficient evidence. Optional `sessions` must have one record per model, trial, case and arm with those four fields, `seconds`, `input_tokens` and `output_tokens`. Use null for missing token counts. Charge earlier passes separately when comparing end-to-end review cost. The scorer never calls models or verifies the supplied gold labels.

Report exact accuracy, incorrect decisive answers divided by all Y/N decisions, decisive answers on U items, unnecessary abstentions, corrections and regressions. Relative error reduction is undefined at a zero baseline. The seeded 2,000-resample percentile interval estimates the **unweighted mean project accuracy change**. The pooled rate can differ. Inspect `complete_panel`, breakdowns, rejected formats and missing trials. Never interpret a closed classification benchmark as a universal hallucination reduction.

## Extending and validating

Trusted source extensions can add recognizers in [prose_claims.py](../feature-atlas/lib/prose_claims.py) before the risk fallback, verification rules in the same module, syntax observers in [flow_facts.py](../feature-atlas/lib/flow_facts.py) and review roles or host callbacks in [answer_review.py](../feature-atlas/lib/answer_review.py). `review_loop` takes explicit audit, dispatch and revise callbacks, reserves outbound serialized bytes and sessions, and rechecks revisions for up to three rounds. The host controls tokens, execution and time. Keep additions opt-in and update the policy identifier when rule semantics change. No project-supplied module is loaded.

The [acceptance tests](../feature-atlas/lib/test_answer_audit.py) cover both languages, stale evidence, mixed reports, unresolved claims, call and assignment paths, automatic semicolon insertion, review budgets, seven harness formats and matched panels. On macOS arm64, a local validation run exercised 6,334 selected files across 20 public projects. The strict checker accepted 760 exact lines and rejected all 760 variants with one added character. This challenge measures exact matching only. The separate model experiment used two excerpts per project. Review handoff tests exercise protocol shapes without authenticating live sessions.

### Local model experiment

The test bank contains 50 short classifications per project, including citations, symbols, substrings, edits, meaning, cross-file changes and ten unknowns. The reference answers were prepared before scoring. Four model profiles each received eight projects, with four projects shared by all profiles. Each session answered one batch of 50. Only complete matched groups enter the primary comparison. An invalid response format after three tries excluded six of 32 groups, all from one profile. That leaves 850 distinct questions from 17 projects and 1,300 model-item observations per condition.

| Input | Correct | Incorrect Y/N decisions | Y/N on insufficient evidence | Unnecessary abstentions |
| --- | ---: | ---: | ---: | ---: |
| Excerpts alone | 1,152 (88.62%) | 131/1,044 | 21/260 | 17 |
| With 0.7.0 verified locations | 1,244 (95.69%) | 45/1,039 | 10/260 | 11 |
| With 0.8.0 evidence | 1,218 (93.69%) | 49/1,022 | 15/260 | 33 |
| With 0.8.0 evidence and a fresh second pass | 1,237 (95.15%) | 57/1,052 | 18/260 | 6 |

Pooled accuracy rose 5.08 percentage points with 0.8.0 evidence versus excerpts alone. The project-weighted change was 4.88 points with a 95% bootstrap interval of −0.45 to +10.94. The extra pass reduced abstentions but made more decisive errors. Both 0.8.0 conditions trailed 0.7.0 in primary accuracy.

A separate sensitivity run required structured JSON for all eight groups of the affected profile, retaining the other three profiles. Across 1,600 matched observations per condition on all 20 projects, accuracy was 87.75%, 98.38%, 97.06% and 98.44% respectively. The final difference from 0.7.0 was one correct answer. These runs overlap and must not be pooled.

These results describe the tested prompts and model profiles. Prompts used selected line evidence, abbreviated IDs for display, limited structural observations and a single fresh review of draft labels by the same model. The experiment did not exercise full strict binding or all four reviewers. The conditions differ in context length, ordering and inference cost. The bank is templated and partly machine-labelled. Open-ended questions were assessed separately. No general superiority to 0.7.0 or reduction in unrestricted prose hallucinations has been established.
